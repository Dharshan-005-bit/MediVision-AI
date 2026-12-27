"""Administrator routes: management, training, monitoring and analytics."""

from __future__ import annotations

import csv
import io
import shutil
import stat
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db
from ..chatbot import SUGGESTIONS
from ..ml.dataset import DatasetError, build_index, list_image_files, resolve_dataset_root, split_samples
from ..ml.inference import clear_model_cache
from ..ml.modalities import MODALITIES, is_valid_modality, modality_label
from ..ml.training import start_training_thread
from ..security import clear_login_attempts, login_blocked, record_failed_login
from ..uploads import delete_stored_file
from ..utils import (
    client_ip,
    dumps_json,
    format_datetime,
    human_size,
    loads_json,
    log_activity,
    notify,
    paginate,
    path_within,
    relative_path,
    resolve_path,
    safe_redirect_target,
    sanitize_folder_name,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")

ARCHITECTURES = {
    "cnn_small": "Compact CNN baseline",
    "mobilenetv2": "MobileNetV2 transfer learning",
}


# ---------------------------------------------------------------------------
# Guard + helpers
# ---------------------------------------------------------------------------

@bp.before_request
def require_admin():
    if request.endpoint == "admin.login":
        return None
    if not g.get("admin"):
        if request.path.startswith("/admin/api/"):
            return jsonify({"ok": False, "error": "Administrator session required."}), 401
        flash("Please sign in with an administrator account.", "warning")
        return redirect(url_for("admin.login", next=request.path))
    return None


def _ensure_settings(admin_id: int) -> dict:
    row = db.query_one("SELECT * FROM admin_settings WHERE admin_id = %s", (admin_id,))
    if not row:
        db.insert(
            "admin_settings",
            {
                "admin_id": admin_id,
                "email_notifications": 1,
                "prediction_alerts": 1,
                "low_confidence_threshold": 0.6,
            },
        )
        row = db.query_one("SELECT * FROM admin_settings WHERE admin_id = %s", (admin_id,))
    return row or {}


def _daily_counts(days: int = 7) -> list[dict]:
    start = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d 00:00:00")
    rows = db.query_all(
        "SELECT SUBSTR(created_at, 1, 10) AS day, status, COUNT(*) AS total "
        "FROM predictions WHERE created_at >= %s GROUP BY SUBSTR(created_at, 1, 10), status",
        (start,),
    )
    buckets = {
        (datetime.now() - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d"): {
            "day": (datetime.now() - timedelta(days=days - 1 - i)).strftime("%a"),
            "completed": 0,
            "failed": 0,
        }
        for i in range(days)
    }
    for row in rows:
        day = str(row["day"])[:10]
        if day in buckets:
            buckets[day]["completed" if row["status"] == "completed" else "failed"] += int(row["total"])
    return list(buckets.values())


def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _inspect_model_artifact(path: Path) -> tuple[int, int]:
    """Load a Keras artefact and return ``(input_size, num_classes)``."""
    import tensorflow as tf

    model = tf.keras.models.load_model(str(path), compile=False)
    input_shape = model.input_shape
    if isinstance(input_shape, list):
        input_shape = input_shape[0]
    if not input_shape or len(input_shape) != 4:
        raise ValueError("The model must accept a single image input (batch, height, width, channels).")
    output_shape = model.output_shape
    if isinstance(output_shape, list):
        output_shape = output_shape[0]
    num_classes = int(output_shape[-1])
    if num_classes < 1:
        raise ValueError("The model has an invalid output shape.")
    input_size = int(input_shape[1] or 128)
    del model
    return input_size, num_classes


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("admin"):
        return redirect(url_for("admin.dashboard"))

    next_target = safe_redirect_target(request.args.get("next") or request.form.get("next"))
    identifier = ""
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        throttle_key = f"admin:{client_ip()}:{identifier.lower()}"

        if login_blocked(throttle_key):
            flash("Too many failed attempts. Wait a few minutes and try again.", "danger")
            return render_template("auth/admin_login.html", identifier=identifier, next_target=next_target), 429

        row = db.query_one(
            "SELECT * FROM admins WHERE username = %s OR email = %s", (identifier, identifier.lower())
        )
        if not row or not check_password_hash(row["password_hash"], password):
            record_failed_login(throttle_key)
            flash("Invalid administrator credentials.", "danger")
            return render_template("auth/admin_login.html", identifier=identifier, next_target=next_target), 401
        if not row["is_active"]:
            flash("This administrator account is disabled.", "warning")
            return render_template("auth/admin_login.html", identifier=identifier, next_target=next_target), 403

        clear_login_attempts(throttle_key)
        db.update("admins", {"last_login_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, "id = %s", (row["id"],))
        _ensure_settings(row["id"])
        session_admin_id = row["id"]
        from flask import session

        session.clear()
        session["admin_id"] = session_admin_id
        log_activity("admin", row["id"], "login", "Administrator signed in", client_ip())
        flash(f"Signed in as {row['full_name']}.", "success")
        return redirect(next_target or url_for("admin.dashboard"))

    return render_template("auth/admin_login.html", identifier=identifier, next_target=next_target)


@bp.post("/logout")
def logout():
    admin = g.get("admin")
    if admin:
        log_activity("admin", admin["id"], "logout", "Administrator signed out", client_ip())
    from flask import session

    session.clear()
    flash("Administrator session ended.", "info")
    return redirect(url_for("admin.login"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@bp.get("/")
def dashboard():
    stats = db.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM users) AS users_total, "
        "(SELECT COUNT(*) FROM users WHERE is_active = 1) AS users_active, "
        "(SELECT COUNT(*) FROM users WHERE created_at >= %s) AS users_new, "
        "(SELECT COUNT(*) FROM medical_images WHERE is_deleted = 0) AS images_total, "
        "(SELECT COUNT(*) FROM predictions) AS predictions_total, "
        "(SELECT COUNT(*) FROM predictions WHERE status = 'completed') AS completed, "
        "(SELECT COUNT(*) FROM predictions WHERE status = 'failed') AS failed, "
        "(SELECT AVG(confidence) FROM predictions WHERE status = 'completed') AS avg_confidence, "
        "(SELECT AVG(latency_ms) FROM predictions WHERE status = 'completed') AS avg_latency, "
        "(SELECT COUNT(*) FROM ai_models WHERE is_active = 1) AS active_models, "
        "(SELECT COUNT(*) FROM datasets) AS datasets, "
        "(SELECT COUNT(*) FROM training_runs WHERE status = 'running') AS runs_running",
        ((datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d 00:00:00"),),
    ) or {}

    modality_rows = db.query_all(
        "SELECT modality, COUNT(*) AS total FROM predictions GROUP BY modality"
    )
    modality_counts = {m: 0 for m in MODALITIES}
    for row in modality_rows:
        modality_counts[row["modality"]] = int(row["total"])

    status_counts = db.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM predictions WHERE status = 'completed') AS completed, "
        "(SELECT COUNT(*) FROM predictions WHERE status = 'failed') AS failed"
    ) or {"completed": 0, "failed": 0}

    model_usage = db.query_all(
        "SELECT m.id, m.name, m.version, m.modality, m.accuracy, m.is_active, "
        "COUNT(p.id) AS uses, AVG(p.latency_ms) AS avg_latency "
        "FROM ai_models m LEFT JOIN predictions p ON p.model_id = m.id AND p.status = 'completed' "
        "GROUP BY m.id, m.name, m.version, m.modality, m.accuracy, m.is_active "
        "ORDER BY uses DESC LIMIT 8"
    )

    active_models = {row["modality"]: row for row in db.query_all("SELECT * FROM ai_models WHERE is_active = 1")}
    recent_activity = db.query_all(
        "SELECT * FROM activity_logs ORDER BY created_at DESC, id DESC LIMIT 9"
    )
    recent_failures = db.query_all(
        "SELECT p.id, p.modality, p.error_message, p.created_at, u.email "
        "FROM predictions p JOIN users u ON u.id = p.user_id "
        "WHERE p.status = 'failed' ORDER BY p.created_at DESC LIMIT 4"
    )
    charts = {
        "modality": {
            "type": "doughnut",
            "labels": [MODALITIES[k]["label"] for k in MODALITIES],
            "values": [modality_counts[k] for k in MODALITIES],
        },
        "status": {
            "type": "bar",
            "labels": ["Completed", "Failed"],
            "values": [int(status_counts["completed"] or 0), int(status_counts["failed"] or 0)],
        },
        "daily": {
            "type": "line",
            "labels": [row["day"] for row in _daily_counts(7)],
            "values": [row["completed"] for row in _daily_counts(7)],
            "label": "Completed analyses",
        },
        "model_usage": {
            "type": "bar",
            "labels": [f"{m['name']}" for m in model_usage],
            "values": [int(m["uses"] or 0) for m in model_usage],
            "label": "Analyses",
        },
    }

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        charts=charts,
        active_models=active_models,
        model_usage=model_usage,
        recent_activity=recent_activity,
        recent_failures=recent_failures,
        modalities=MODALITIES,
    )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

@bp.get("/users")
def users():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    page = request.args.get("page", 1, type=int)

    sql = (
        "SELECT u.*, "
        "(SELECT COUNT(*) FROM medical_images i WHERE i.user_id = u.id) AS images, "
        "(SELECT COUNT(*) FROM predictions p WHERE p.user_id = u.id) AS predictions "
        "FROM users u WHERE 1 = 1"
    )
    params: list = []
    if q:
        sql += " AND (u.full_name LIKE %s OR u.email LIKE %s)"
        params.extend([f"%{q}%", f"%{q}%"])
    if status == "active":
        sql += " AND u.is_active = 1"
    elif status == "inactive":
        sql += " AND u.is_active = 0"
    sql += " ORDER BY u.created_at DESC, u.id DESC"

    result = paginate(sql, tuple(params), page=page, per_page=10)
    return render_template("admin/users.html", result=result, q=q, status=status)


@bp.get("/users/<int:user_id>")
def user_detail(user_id: int):
    user = db.query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    if not user:
        abort(404)
    stats = db.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM medical_images WHERE user_id = %s) AS images, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s) AS predictions, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s AND status = 'failed') AS failed, "
        "(SELECT AVG(confidence) FROM predictions WHERE user_id = %s AND status = 'completed') AS avg_confidence, "
        "(SELECT COUNT(*) FROM reports WHERE user_id = %s) AS reports",
        (user_id, user_id, user_id, user_id, user_id),
    ) or {}
    predictions = db.query_all(
        "SELECT p.*, i.original_filename, m.name AS model_name FROM predictions p "
        "JOIN medical_images i ON i.id = p.image_id "
        "LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE p.user_id = %s ORDER BY p.created_at DESC LIMIT 8",
        (user_id,),
    )
    activity = db.query_all(
        "SELECT * FROM activity_logs WHERE actor_type = 'user' AND actor_id = %s "
        "ORDER BY created_at DESC LIMIT 12",
        (user_id,),
    )
    images = db.query_all(
        "SELECT * FROM medical_images WHERE user_id = %s ORDER BY uploaded_at DESC LIMIT 8",
        (user_id,),
    )
    return render_template(
        "admin/user_detail.html",
        user=user,
        stats=stats,
        predictions=predictions,
        activity=activity,
        images=images,
        modalities=MODALITIES,
    )


@bp.post("/users/<int:user_id>/toggle")
def toggle_user(user_id: int):
    user = db.query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    if not user:
        abort(404)
    new_state = 0 if user["is_active"] else 1
    db.update("users", {"is_active": new_state}, "id = %s", (user_id,))
    if new_state:
        notify("Account reactivated", "Your MediVision AI account has been reactivated by an administrator.",
               user_id=user_id, type_="success")
    else:
        notify("Account deactivated", "Your MediVision AI account has been deactivated by an administrator.",
               user_id=user_id, type_="warning")
    log_activity("admin", g.admin["id"], "user_toggled",
                 f"User #{user_id} set {'active' if new_state else 'inactive'}", client_ip())
    flash(f"User {'activated' if new_state else 'deactivated'}.", "success")
    return redirect(safe_redirect_target(request.form.get("next")) or url_for("admin.users"))


@bp.post("/users/<int:user_id>/notify")
def notify_user(user_id: int):
    user = db.query_one("SELECT id FROM users WHERE id = %s", (user_id,))
    if not user:
        abort(404)
    title = (request.form.get("title") or "").strip()[:150]
    message = (request.form.get("message") or "").strip()[:500]
    if not title or not message:
        flash("Enter a title and message for the notification.", "warning")
    else:
        notify(title, message, user_id=user_id, type_="info")
        log_activity("admin", g.admin["id"], "notification_sent", f"To user #{user_id}: {title}", client_ip())
        flash("Notification sent to the user.", "success")
    return redirect(url_for("admin.user_detail", user_id=user_id))


@bp.post("/users/<int:user_id>/delete")
def delete_user(user_id: int):
    user = db.query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    if not user:
        abort(404)

    images = db.query_all("SELECT file_path FROM medical_images WHERE user_id = %s", (user_id,))
    heatmaps = db.query_all(
        "SELECT gradcam_heatmap_path, gradcam_overlay_path FROM predictions WHERE user_id = %s", (user_id,)
    )
    reports = db.query_all("SELECT file_path FROM reports WHERE user_id = %s", (user_id,))
    folder = Path(current_app.config["UPLOAD_DIR"]) / str(user_id)

    db.execute("DELETE FROM users WHERE id = %s", (user_id,))
    for image in images:
        delete_stored_file(image["file_path"])
    for row in heatmaps:
        delete_stored_file(row["gradcam_heatmap_path"])
        delete_stored_file(row["gradcam_overlay_path"])
    for report in reports:
        delete_stored_file(report["file_path"])
    shutil.rmtree(folder, ignore_errors=True)

    log_activity("admin", g.admin["id"], "user_deleted",
                 f"Deleted user #{user_id} ({user['email']}) and their data", client_ip())
    flash("User and all associated records were deleted.", "success")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

@bp.get("/images")
def images():
    q = (request.args.get("q") or "").strip()
    modality = (request.args.get("modality") or "").strip().lower()
    page = request.args.get("page", 1, type=int)

    sql = (
        "SELECT i.*, u.full_name, u.email, "
        "(SELECT COUNT(*) FROM predictions p WHERE p.image_id = i.id) AS predictions "
        "FROM medical_images i JOIN users u ON u.id = i.user_id WHERE i.is_deleted = 0"
    )
    params: list = []
    if is_valid_modality(modality):
        sql += " AND i.modality = %s"
        params.append(modality)
    if q:
        sql += " AND (i.original_filename LIKE %s OR u.email LIKE %s OR u.full_name LIKE %s)"
        params.extend([f"%{q}%"] * 3)
    sql += " ORDER BY i.uploaded_at DESC, i.id DESC"

    result = paginate(sql, tuple(params), page=page, per_page=12)
    return render_template("admin/images.html", result=result, q=q, modality=modality, modalities=MODALITIES)


@bp.post("/images/<int:image_id>/delete")
def delete_image(image_id: int):
    image = db.query_one("SELECT * FROM medical_images WHERE id = %s", (image_id,))
    if not image:
        abort(404)
    predictions = db.query_all(
        "SELECT id, gradcam_heatmap_path, gradcam_overlay_path FROM predictions WHERE image_id = %s",
        (image_id,),
    )
    reports = db.query_all(
        "SELECT r.file_path FROM reports r JOIN predictions p ON p.id = r.prediction_id WHERE p.image_id = %s",
        (image_id,),
    )

    db.execute("DELETE FROM medical_images WHERE id = %s", (image_id,))
    delete_stored_file(image["file_path"])
    for row in predictions:
        delete_stored_file(row["gradcam_heatmap_path"])
        delete_stored_file(row["gradcam_overlay_path"])
    for report in reports:
        delete_stored_file(report["file_path"])

    log_activity("admin", g.admin["id"], "image_deleted",
                 f"Deleted image #{image_id} ({image['original_filename']})", client_ip())
    flash("Image, its predictions and reports were deleted.", "success")
    return redirect(safe_redirect_target(request.form.get("next")) or url_for("admin.images"))


# ---------------------------------------------------------------------------
# Predictions
# ---------------------------------------------------------------------------

@bp.get("/predictions")
def predictions():
    q = (request.args.get("q") or "").strip()
    modality = (request.args.get("modality") or "").strip().lower()
    status = (request.args.get("status") or "").strip().lower()
    page = request.args.get("page", 1, type=int)

    sql = (
        "SELECT p.*, i.original_filename, u.full_name, u.email, m.name AS model_name, "
        "m.version AS model_version "
        "FROM predictions p "
        "JOIN medical_images i ON i.id = p.image_id "
        "JOIN users u ON u.id = p.user_id "
        "LEFT JOIN ai_models m ON m.id = p.model_id WHERE 1 = 1"
    )
    params: list = []
    if is_valid_modality(modality):
        sql += " AND p.modality = %s"
        params.append(modality)
    if status in {"completed", "failed"}:
        sql += " AND p.status = %s"
        params.append(status)
    if q:
        sql += " AND (u.email LIKE %s OR u.full_name LIKE %s OR i.original_filename LIKE %s)"
        params.extend([f"%{q}%"] * 3)
    sql += " ORDER BY p.created_at DESC, p.id DESC"

    result = paginate(sql, tuple(params), page=page, per_page=12)
    return render_template(
        "admin/predictions.html",
        result=result,
        q=q,
        modality=modality,
        status=status,
        modalities=MODALITIES,
    )


@bp.get("/predictions/<int:prediction_id>")
def prediction_detail(prediction_id: int):
    prediction = db.query_one(
        "SELECT p.*, i.original_filename, i.width, i.height, i.file_size, i.file_path AS image_file_path, "
        "u.full_name, u.email, u.id AS user_ref, m.name AS model_name, m.version AS model_version, "
        "m.architecture, m.is_demo "
        "FROM predictions p JOIN medical_images i ON i.id = p.image_id "
        "JOIN users u ON u.id = p.user_id LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE p.id = %s",
        (prediction_id,),
    )
    if not prediction:
        abort(404)
    scores = loads_json(prediction.get("class_scores_json"), {}) or {}
    rows = sorted(zip(scores.get("labels", []), scores.get("scores", [])), key=lambda p: p[1], reverse=True)
    return render_template(
        "admin/prediction_detail.html",
        p=prediction,
        class_rows=rows,
        modality=MODALITIES.get(prediction["modality"], {}),
    )


@bp.post("/predictions/<int:prediction_id>/delete")
def delete_prediction(prediction_id: int):
    prediction = db.query_one("SELECT * FROM predictions WHERE id = %s", (prediction_id,))
    if not prediction:
        abort(404)
    reports = db.query_all("SELECT file_path FROM reports WHERE prediction_id = %s", (prediction_id,))
    db.execute("DELETE FROM predictions WHERE id = %s", (prediction_id,))
    delete_stored_file(prediction["gradcam_heatmap_path"])
    delete_stored_file(prediction["gradcam_overlay_path"])
    for report in reports:
        delete_stored_file(report["file_path"])
    log_activity("admin", g.admin["id"], "prediction_deleted", f"Deleted prediction #{prediction_id}", client_ip())
    flash("Prediction record deleted.", "success")
    return redirect(url_for("admin.predictions"))


# ---------------------------------------------------------------------------
# AI models
# ---------------------------------------------------------------------------

@bp.get("/models")
def models():
    rows = db.query_all(
        "SELECT m.*, a.full_name AS creator, "
        "(SELECT COUNT(*) FROM predictions p WHERE p.model_id = m.id) AS uses "
        "FROM ai_models m LEFT JOIN admins a ON a.id = m.created_by "
        "ORDER BY m.modality, m.created_at DESC"
    )
    return render_template(
        "admin/models.html",
        models=rows,
        modalities=MODALITIES,
        architectures=ARCHITECTURES,
        active_by_modality={r["modality"]: r for r in rows if r["is_active"]},
    )


@bp.post("/models/upload")
def upload_model():
    name = (request.form.get("name") or "").strip()
    version = (request.form.get("version") or "").strip()
    modality = (request.form.get("modality") or "").strip().lower()
    architecture = (request.form.get("architecture") or "cnn_small").strip()
    labels_raw = request.form.get("labels") or ""
    normal_raw = request.form.get("normal_labels") or ""
    description = (request.form.get("description") or "").strip()
    is_demo = 1 if request.form.get("is_demo") == "on" else 0
    upload = request.files.get("model_file")

    labels = [label.strip() for label in labels_raw.replace("\n", ",").split(",") if label.strip()]
    normal_labels = [label.strip() for label in normal_raw.replace("\n", ",").split(",") if label.strip()]

    errors = []
    if len(name) < 3:
        errors.append("Model name must be at least 3 characters.")
    if not version:
        errors.append("A model version is required.")
    if not is_valid_modality(modality):
        errors.append("Choose a valid modality.")
    if len(labels) < 2:
        errors.append("Provide at least two class labels, comma separated.")
    if not upload or not upload.filename:
        errors.append("Select a .keras or .h5 model file.")

    if upload and upload.filename:
        suffix = Path(upload.filename).suffix.lower()
        if suffix not in current_app.config["ALLOWED_MODEL_EXTENSIONS"]:
            errors.append("Model files must use the .keras or .h5 extension.")

    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("admin.models"))

    upload.stream.seek(0, 2)
    size = upload.stream.tell()
    upload.stream.seek(0)
    if size > current_app.config["MODEL_MAX_MB"] * 1024 * 1024:
        flash(f"Model file is too large (max {current_app.config['MODEL_MAX_MB']} MB).", "danger")
        return redirect(url_for("admin.models"))

    existing = db.query_one("SELECT id FROM ai_models WHERE name = %s AND version = %s", (name, version))
    if existing:
        flash("A model with that name and version already exists. Use a new version number.", "danger")
        return redirect(url_for("admin.models"))

    model_dir = Path(current_app.config["MODEL_DIR"])
    model_dir.mkdir(parents=True, exist_ok=True)
    temp_path = model_dir / f"pending_{uuid.uuid4().hex}{suffix}"
    upload.save(temp_path)

    try:
        input_size, num_classes = _inspect_model_artifact(temp_path)
        if num_classes not in (len(labels), 1):
            raise ValueError(
                f"The model outputs {num_classes} class scores but {len(labels)} labels were supplied."
            )
        if num_classes == 1 and len(labels) != 2:
            raise ValueError("A single-output model requires exactly two labels.")
        if not 32 <= input_size <= 512:
            raise ValueError(f"Unsupported input size {input_size}px.")
        final_path = model_dir / (
            f"{sanitize_folder_name(modality)}_{sanitize_folder_name(name)}_"
            f"v{sanitize_folder_name(version)}_{uuid.uuid4().hex[:8]}{suffix}"
        )
        temp_path.replace(final_path)
    except Exception as exc:
        temp_path.unlink(missing_ok=True)
        flash(f"The model file could not be validated: {exc}", "danger")
        return redirect(url_for("admin.models"))

    model_id = db.insert(
        "ai_models",
        {
            "name": name[:150],
            "version": version[:40],
            "modality": modality,
            "architecture": architecture[:60],
            "description": description[:2000] or None,
            "model_path": relative_path(final_path),
            "labels_json": dumps_json(labels),
            "normal_labels_json": dumps_json(normal_labels),
            "input_size": input_size,
            "num_classes": len(labels),
            "is_active": 0,
            "is_demo": is_demo,
            "created_by": g.admin["id"],
        },
    )
    log_activity("admin", g.admin["id"], "model_uploaded",
                 f"Model #{model_id} {name} v{version} for {modality}", client_ip())
    notify("Model uploaded", f"“{name}” v{version} was uploaded and is inactive until you activate it.",
           admin_only=True, type_="info", link="/admin/models")
    flash("Model uploaded. Review its metadata, then activate it for inference.", "success")
    return redirect(url_for("admin.models"))


@bp.post("/models/<int:model_id>/activate")
def activate_model(model_id: int):
    model = db.query_one("SELECT * FROM ai_models WHERE id = %s", (model_id,))
    if not model:
        abort(404)
    artifact = resolve_path(model["model_path"])
    if not artifact or not Path(artifact).exists():
        flash("The model artefact is missing on disk and cannot be activated.", "danger")
        return redirect(url_for("admin.models"))

    db.execute(
        "UPDATE ai_models SET is_active = 0 WHERE modality = %s AND id <> %s",
        (model["modality"], model_id),
    )
    db.update("ai_models", {"is_active": 1, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
              "id = %s", (model_id,))
    clear_model_cache()
    log_activity("admin", g.admin["id"], "model_activated",
                 f"Activated model #{model_id} ({model['name']} v{model['version']}) for {model['modality']}", client_ip())
    notify("Model activated",
           f"“{model['name']}” v{model['version']} is now the live {modality_label(model['modality'])} model.",
           admin_only=True, type_="success", link="/admin/models")
    flash(f"{model['name']} v{model['version']} is now active for {modality_label(model['modality'])}.", "success")
    return redirect(url_for("admin.models"))


@bp.post("/models/<int:model_id>/deactivate")
def deactivate_model(model_id: int):
    model = db.query_one("SELECT * FROM ai_models WHERE id = %s", (model_id,))
    if not model:
        abort(404)
    db.update("ai_models", {"is_active": 0}, "id = %s", (model_id,))
    clear_model_cache(model_id)
    log_activity("admin", g.admin["id"], "model_deactivated",
                 f"Deactivated model #{model_id} ({model['name']})", client_ip())
    flash("Model deactivated. Analyses for this modality will fail until another model is activated.", "warning")
    return redirect(url_for("admin.models"))


@bp.post("/models/<int:model_id>/edit")
def edit_model(model_id: int):
    model = db.query_one("SELECT * FROM ai_models WHERE id = %s", (model_id,))
    if not model:
        abort(404)
    labels = [l.strip() for l in (request.form.get("labels") or "").replace("\n", ",").split(",") if l.strip()]
    normal_labels = [
        l.strip() for l in (request.form.get("normal_labels") or "").replace("\n", ",").split(",") if l.strip()
    ]
    description = (request.form.get("description") or "").strip()
    is_demo = 1 if request.form.get("is_demo") == "on" else 0

    if len(labels) != int(model["num_classes"]):
        flash(f"This model expects exactly {model['num_classes']} labels.", "danger")
        return redirect(url_for("admin.models"))

    db.update(
        "ai_models",
        {
            "labels_json": dumps_json(labels),
            "normal_labels_json": dumps_json(normal_labels),
            "description": description[:2000] or None,
            "is_demo": is_demo,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "id = %s",
        (model_id,),
    )
    clear_model_cache(model_id)
    log_activity("admin", g.admin["id"], "model_edited", f"Updated model #{model_id}", client_ip())
    flash("Model metadata updated.", "success")
    return redirect(url_for("admin.models"))


@bp.post("/models/<int:model_id>/delete")
def delete_model(model_id: int):
    model = db.query_one("SELECT * FROM ai_models WHERE id = %s", (model_id,))
    if not model:
        abort(404)
    if model["is_active"]:
        flash("Deactivate the model before deleting it.", "warning")
        return redirect(url_for("admin.models"))
    delete_stored_file(model["model_path"])
    db.execute("DELETE FROM ai_models WHERE id = %s", (model_id,))
    clear_model_cache(model_id)
    log_activity("admin", g.admin["id"], "model_deleted",
                 f"Deleted model #{model_id} ({model['name']} v{model['version']})", client_ip())
    flash("Model deleted.", "success")
    return redirect(url_for("admin.models"))


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------

def _safe_extract(zip_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name.startswith("__MACOSX") or "/._" in name or name.startswith("."):
                continue
            mode = info.external_attr >> 16
            entry_type = stat.S_IFMT(mode)
            # Python's ZipFile.writestr() stores only permission bits and no file
            # type, so an absent type is accepted; symlinks/devices are rejected.
            if entry_type not in (0, stat.S_IFREG):
                continue
            target = destination / name
            if not path_within(destination, target):
                raise DatasetError("The archive contains an unsafe path.")
            if info.file_size > 50 * 1024 * 1024:
                raise DatasetError(f"“{name}” exceeds the 50 MB per-file limit.")
            total += info.file_size
            if total > 2 * 1024 * 1024 * 1024:
                raise DatasetError("The uncompressed dataset exceeds 2 GB.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, open(target, "wb") as sink:
                shutil.copyfileobj(source, sink)


@bp.get("/datasets")
def datasets():
    rows = db.query_all(
        "SELECT d.*, a.full_name AS uploader, "
        "(SELECT COUNT(*) FROM training_runs r WHERE r.dataset_id = d.id) AS runs "
        "FROM datasets d LEFT JOIN admins a ON a.id = d.uploaded_by "
        "ORDER BY d.created_at DESC"
    )
    for row in rows:
        row["class_names"] = loads_json(row.get("class_names_json"), []) or []
    return render_template("admin/datasets.html", datasets=rows, modalities=MODALITIES)


@bp.get("/datasets/<int:dataset_id>")
def dataset_detail(dataset_id: int):
    dataset = db.query_one("SELECT * FROM datasets WHERE id = %s", (dataset_id,))
    if not dataset:
        abort(404)
    class_names = loads_json(dataset.get("class_names_json"), []) or []
    root = resolve_path(dataset["root_path"])
    counts = {}
    total = 0
    for name in class_names:
        folder = Path(root) / name
        count = len(list_image_files(folder))
        counts[name] = count
        total += count
    runs = db.query_all(
        "SELECT r.*, m.name AS model_name_ref FROM training_runs r "
        "LEFT JOIN ai_models m ON m.id = r.model_id WHERE r.dataset_id = %s "
        "ORDER BY r.created_at DESC",
        (dataset_id,),
    )
    split_preview = {}
    try:
        _, samples = build_index(root)
        train, val = split_samples(samples, float(dataset["train_split"]))
        split_preview = {"train": len(train), "val": len(val), "total": len(samples)}
    except DatasetError:
        split_preview = {"train": 0, "val": 0, "total": 0}
    return render_template(
        "admin/dataset_detail.html",
        dataset=dataset,
        counts=counts,
        total=total,
        runs=runs,
        modalities=MODALITIES,
        split_preview=split_preview,
    )


@bp.post("/datasets/upload")
def upload_dataset():
    name = (request.form.get("name") or "").strip()
    modality = (request.form.get("modality") or "").strip().lower()
    description = (request.form.get("description") or "").strip()
    train_split_raw = request.form.get("train_split", "0.8")
    archive = request.files.get("dataset_zip")

    if not is_valid_modality(modality):
        flash("Choose a valid modality for the dataset.", "danger")
        return redirect(url_for("admin.datasets"))
    if not archive or not archive.filename:
        flash("Select a .zip archive containing one folder per class.", "danger")
        return redirect(url_for("admin.datasets"))
    if Path(archive.filename).suffix.lower() != ".zip":
        flash("Datasets must be uploaded as a .zip archive.", "danger")
        return redirect(url_for("admin.datasets"))

    try:
        train_split = float(train_split_raw)
    except ValueError:
        train_split = 0.8
    train_split = min(max(train_split, 0.5), 0.95)

    archive.stream.seek(0, 2)
    size = archive.stream.tell()
    archive.stream.seek(0)
    if size > current_app.config["DATASET_MAX_MB"] * 1024 * 1024:
        flash(f"Archive exceeds the {current_app.config['DATASET_MAX_MB']} MB limit.", "danger")
        return redirect(url_for("admin.datasets"))

    slug = sanitize_folder_name(name or Path(archive.filename).stem)
    destination = Path(current_app.config["DATASET_DIR"]) / f"{slug}_{uuid.uuid4().hex[:8]}"
    temp_zip = destination.with_suffix(".zip")
    destination.parent.mkdir(parents=True, exist_ok=True)
    archive.save(temp_zip)

    try:
        _safe_extract(temp_zip, destination)
        temp_zip.unlink(missing_ok=True)
        root = resolve_dataset_root(destination)
        class_names, samples = build_index(root)
        db.insert(
            "datasets",
            {
                "name": (name or slug)[:150],
                "modality": modality,
                "description": description[:2000] or None,
                "root_path": relative_path(root),
                "class_names_json": dumps_json(class_names),
                "num_images": len(samples),
                "num_classes": len(class_names),
                "train_split": train_split,
                "status": "ready",
                "uploaded_by": g.admin["id"],
            },
        )
    except (DatasetError, zipfile.BadZipFile, OSError) as exc:
        shutil.rmtree(destination, ignore_errors=True)
        temp_zip.unlink(missing_ok=True)
        flash(f"Dataset could not be imported: {exc}", "danger")
        return redirect(url_for("admin.datasets"))

    log_activity("admin", g.admin["id"], "dataset_uploaded",
                 f"Dataset “{name}” ({len(samples)} images, {len(class_names)} classes)", client_ip())
    flash(f"Dataset imported: {len(samples)} images across {len(class_names)} classes.", "success")
    return redirect(url_for("admin.datasets"))


@bp.post("/datasets/register")
def register_dataset():
    name = (request.form.get("name") or "").strip()
    modality = (request.form.get("modality") or "").strip().lower()
    path_raw = (request.form.get("root_path") or "").strip()
    description = (request.form.get("description") or "").strip()

    if not is_valid_modality(modality) or not path_raw:
        flash("Provide a dataset name, modality and server path.", "danger")
        return redirect(url_for("admin.datasets"))

    dataset_root = Path(current_app.config["DATASET_DIR"])
    candidate = Path(path_raw)
    if not candidate.is_absolute():
        candidate = dataset_root / candidate
    if not path_within(dataset_root, candidate):
        flash("Server paths must live inside the configured dataset directory.", "danger")
        return redirect(url_for("admin.datasets"))

    try:
        root = resolve_dataset_root(candidate)
        class_names, samples = build_index(root)
    except (DatasetError, OSError) as exc:
        flash(f"Dataset could not be registered: {exc}", "danger")
        return redirect(url_for("admin.datasets"))

    db.insert(
        "datasets",
        {
            "name": (name or candidate.name)[:150],
            "modality": modality,
            "description": description[:2000] or None,
            "root_path": relative_path(root),
            "class_names_json": dumps_json(class_names),
            "num_images": len(samples),
            "num_classes": len(class_names),
            "train_split": 0.8,
            "status": "ready",
            "uploaded_by": g.admin["id"],
        },
    )
    log_activity("admin", g.admin["id"], "dataset_registered", f"Registered dataset at {root}", client_ip())
    flash("Dataset registered from the server directory.", "success")
    return redirect(url_for("admin.datasets"))


@bp.post("/datasets/<int:dataset_id>/delete")
def delete_dataset(dataset_id: int):
    dataset = db.query_one("SELECT * FROM datasets WHERE id = %s", (dataset_id,))
    if not dataset:
        abort(404)
    root = resolve_path(dataset["root_path"])
    dataset_dir = Path(current_app.config["DATASET_DIR"])
    db.execute("DELETE FROM datasets WHERE id = %s", (dataset_id,))
    if root and path_within(dataset_dir, root):
        shutil.rmtree(Path(root), ignore_errors=True)
    log_activity("admin", g.admin["id"], "dataset_deleted", f"Deleted dataset #{dataset_id}", client_ip())
    flash("Dataset and its training runs were deleted.", "success")
    return redirect(url_for("admin.datasets"))


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------

@bp.get("/training")
def training():
    runs = db.query_all(
        "SELECT r.*, d.name AS dataset_name, d.modality, a.full_name AS admin_name, "
        "m.name AS registered_model "
        "FROM training_runs r "
        "JOIN datasets d ON d.id = r.dataset_id "
        "LEFT JOIN admins a ON a.id = r.admin_id "
        "LEFT JOIN ai_models m ON m.id = r.model_id "
        "ORDER BY r.created_at DESC, r.id DESC"
    )
    datasets = db.query_all("SELECT id, name, modality, num_images, num_classes FROM datasets WHERE status = 'ready' ORDER BY name")
    return render_template(
        "admin/training.html",
        runs=runs,
        datasets=datasets,
        architectures=ARCHITECTURES,
        modalities=MODALITIES,
    )


@bp.post("/training/new")
def start_training():
    dataset_id = request.form.get("dataset_id", type=int)
    model_name = (request.form.get("model_name") or "").strip()
    version = (request.form.get("version") or "").strip()
    architecture = (request.form.get("architecture") or "cnn_small").strip()
    epochs = request.form.get("epochs", type=int) or 8
    batch_size = request.form.get("batch_size", type=int) or 16
    image_size = request.form.get("image_size", type=int) or 128
    learning_rate_raw = request.form.get("learning_rate", "0.001")

    try:
        learning_rate = float(learning_rate_raw)
    except ValueError:
        learning_rate = 0.001

    dataset = db.query_one("SELECT * FROM datasets WHERE id = %s", (dataset_id,)) if dataset_id else None
    errors = []
    if not dataset:
        errors.append("Choose a dataset to train on.")
    elif dataset["status"] != "ready":
        errors.append("The selected dataset is not ready for training.")
    if len(model_name) < 3:
        errors.append("Enter a model name of at least 3 characters.")
    if not version:
        errors.append("Enter a version label, for example v1.")
    if architecture not in ARCHITECTURES:
        errors.append("Choose a supported architecture.")
    if not 1 <= epochs <= current_app.config["TRAINING_MAX_EPOCHS"]:
        errors.append(f"Epochs must be between 1 and {current_app.config['TRAINING_MAX_EPOCHS']}.")
    if not 2 <= batch_size <= 64:
        errors.append("Batch size must be between 2 and 64.")
    if not 64 <= image_size <= 256:
        errors.append("Image size must be between 64 and 256 pixels.")
    if not 0.00001 <= learning_rate <= 0.1:
        errors.append("Learning rate must be between 0.00001 and 0.1.")
    if dataset and db.query_one(
        "SELECT id FROM ai_models WHERE name = %s AND version = %s", (model_name, version)
    ):
        errors.append("A model with that name and version already exists. Choose a new version.")

    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("admin.training"))

    run_id = db.insert(
        "training_runs",
        {
            "dataset_id": dataset_id,
            "admin_id": g.admin["id"],
            "model_name": model_name[:150],
            "version": version[:40],
            "architecture": architecture,
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "image_size": image_size,
            "status": "queued",
            "progress": 0,
            "message": "Queued",
        },
    )
    log_activity("admin", g.admin["id"], "training_started",
                 f"Run #{run_id} for {model_name} v{version} on dataset “{dataset['name']}”", client_ip())
    start_training_thread(current_app._get_current_object(), run_id)
    flash("Training started. Progress is shown live on this page.", "success")
    return redirect(url_for("admin.training_detail", run_id=run_id))


@bp.get("/training/<int:run_id>")
def training_detail(run_id: int):
    run = db.query_one(
        "SELECT r.*, d.name AS dataset_name, d.modality, d.train_split, d.num_images, "
        "a.full_name AS admin_name "
        "FROM training_runs r JOIN datasets d ON d.id = r.dataset_id "
        "LEFT JOIN admins a ON a.id = r.admin_id WHERE r.id = %s",
        (run_id,),
    )
    if not run:
        abort(404)
    history = loads_json(run.get("history_json"), {}) or {}
    matrix = loads_json(run.get("confusion_matrix_json"), []) or []
    class_names = loads_json(run.get("class_names_json"), []) or []
    model = db.query_one("SELECT * FROM ai_models WHERE id = %s", (run["model_id"],)) if run["model_id"] else None
    charts = {
        "accuracy": {
            "type": "line",
            "labels": [f"E{i + 1}" for i in range(len(history.get("accuracy", [])))],
            "values": [round(v * 100, 2) for v in history.get("accuracy", [])],
            "values2": [round(v * 100, 2) for v in history.get("val_accuracy", [])],
            "label": "Training accuracy %",
            "label2": "Validation accuracy %",
        },
        "loss": {
            "type": "line",
            "labels": [f"E{i + 1}" for i in range(len(history.get("loss", [])))],
            "values": [round(v, 4) for v in history.get("loss", [])],
            "values2": [round(v, 4) for v in history.get("val_loss", [])],
            "label": "Training loss",
            "label2": "Validation loss",
        },
    }
    return render_template(
        "admin/training_detail.html",
        run=run,
        history=history,
        matrix=matrix,
        class_names=class_names,
        model=model,
        charts=charts,
        modalities=MODALITIES,
    )


@bp.get("/api/training/<int:run_id>")
def training_status(run_id: int):
    run = db.query_one("SELECT * FROM training_runs WHERE id = %s", (run_id,))
    if not run:
        return jsonify({"ok": False, "error": "Not found"}), 404
    return jsonify(
        {
            "ok": True,
            "status": run["status"],
            "progress": int(run["progress"] or 0),
            "current_epoch": int(run["current_epoch"] or 0),
            "epochs": int(run["epochs"] or 0),
            "message": run.get("message") or "",
            "accuracy": float(run["accuracy"]) if run["accuracy"] is not None else None,
            "val_accuracy": float(run["val_accuracy"]) if run["val_accuracy"] is not None else None,
            "precision": float(run["precision_score"]) if run["precision_score"] is not None else None,
            "recall": float(run["recall_score"]) if run["recall_score"] is not None else None,
            "f1": float(run["f1_score"]) if run["f1_score"] is not None else None,
            "model_id": run["model_id"],
            "history": loads_json(run.get("history_json"), {}) or {},
            "log": (run.get("log_text") or "")[-4000:],
        }
    )


# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------

@bp.get("/monitoring")
def monitoring():
    models_rows = db.query_all(
        "SELECT m.*, "
        "(SELECT COUNT(*) FROM predictions p WHERE p.model_id = m.id AND p.status = 'completed') AS uses, "
        "(SELECT AVG(p.latency_ms) FROM predictions p WHERE p.model_id = m.id AND p.status = 'completed') AS avg_latency "
        "FROM ai_models m ORDER BY m.modality, m.created_at DESC"
    )
    runs = db.query_all(
        "SELECT r.*, d.name AS dataset_name, d.modality FROM training_runs r "
        "JOIN datasets d ON d.id = r.dataset_id WHERE r.status = 'completed' "
        "ORDER BY r.finished_at DESC LIMIT 12"
    )
    modality_stats = db.query_all(
        "SELECT modality, COUNT(*) AS total, "
        "SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed, "
        "AVG(CASE WHEN status = 'completed' THEN confidence END) AS avg_confidence, "
        "AVG(CASE WHEN status = 'completed' THEN latency_ms END) AS avg_latency "
        "FROM predictions GROUP BY modality"
    )
    charts = {
        "accuracy": {
            "type": "bar",
            "labels": [f"{m['name']} {m['version']}" for m in models_rows if m.get("accuracy") is not None],
            "values": [round(float(m["accuracy"]) * 100, 2) for m in models_rows if m.get("accuracy") is not None],
            "label": "Validation accuracy %",
        },
        "f1": {
            "type": "bar",
            "labels": [f"{m['name']} {m['version']}" for m in models_rows if m.get("f1_score") is not None],
            "values": [round(float(m["f1_score"]) * 100, 2) for m in models_rows if m.get("f1_score") is not None],
            "label": "Macro F1 %",
        },
    }
    return render_template(
        "admin/monitoring.html",
        models=models_rows,
        runs=runs,
        modality_stats=modality_stats,
        charts=charts,
        modalities=MODALITIES,
    )


# ---------------------------------------------------------------------------
# Analytics + CSV export
# ---------------------------------------------------------------------------

@bp.get("/analytics")
def analytics():
    stats = db.query_one(
        "SELECT COUNT(*) AS predictions, "
        "SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed, "
        "SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed, "
        "AVG(CASE WHEN status = 'completed' THEN confidence END) AS avg_confidence, "
        "AVG(CASE WHEN status = 'completed' THEN latency_ms END) AS avg_latency "
        "FROM predictions"
    ) or {}
    low_confidence = db.query_scalar(
        "SELECT COUNT(*) AS c FROM predictions WHERE status = 'completed' AND confidence < %s",
        (current_app.config["LOW_CONFIDENCE_THRESHOLD"],),
        0,
    )
    modality_stats = db.query_all(
        "SELECT modality, COUNT(*) AS total, "
        "SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed, "
        "AVG(CASE WHEN status = 'completed' THEN confidence END) AS avg_confidence, "
        "AVG(CASE WHEN status = 'completed' THEN latency_ms END) AS avg_latency "
        "FROM predictions GROUP BY modality"
    )
    top_users = db.query_all(
        "SELECT u.id, u.full_name, u.email, COUNT(p.id) AS analyses "
        "FROM users u LEFT JOIN predictions p ON p.user_id = u.id "
        "GROUP BY u.id, u.full_name, u.email ORDER BY analyses DESC LIMIT 6"
    )
    daily = _daily_counts(14)
    charts = {
        "modality": {
            "type": "doughnut",
            "labels": [modality_label(row["modality"]) for row in modality_stats],
            "values": [int(row["total"] or 0) for row in modality_stats],
        },
        "confidence": {
            "type": "bar",
            "labels": [modality_label(row["modality"]) for row in modality_stats],
            "values": [round(float(row["avg_confidence"] or 0) * 100, 2) for row in modality_stats],
            "label": "Average confidence %",
        },
        "daily": {
            "type": "bar",
            "labels": [row["day"] for row in daily],
            "values": [row["completed"] for row in daily],
            "label": "Completed analyses",
        },
        "latency": {
            "type": "bar",
            "labels": [modality_label(row["modality"]) for row in modality_stats],
            "values": [round(float(row["avg_latency"] or 0), 1) for row in modality_stats],
            "label": "Average latency (ms)",
        },
    }
    return render_template(
        "admin/analytics.html",
        stats=stats,
        low_confidence=low_confidence,
        modality_stats=modality_stats,
        top_users=top_users,
        charts=charts,
        modalities=MODALITIES,
        threshold=current_app.config["LOW_CONFIDENCE_THRESHOLD"],
    )


@bp.get("/analytics/export.csv")
def export_predictions_csv():
    modality = (request.args.get("modality") or "").strip().lower()
    status = (request.args.get("status") or "").strip().lower()
    sql = (
        "SELECT p.id, p.created_at, u.full_name, u.email, i.original_filename, p.modality, "
        "p.predicted_label, p.confidence, p.is_abnormal, p.status, p.latency_ms, "
        "m.name AS model_name, m.version AS model_version "
        "FROM predictions p JOIN users u ON u.id = p.user_id "
        "JOIN medical_images i ON i.id = p.image_id LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE 1 = 1"
    )
    params: list = []
    if is_valid_modality(modality):
        sql += " AND p.modality = %s"
        params.append(modality)
    if status in {"completed", "failed"}:
        sql += " AND p.status = %s"
        params.append(status)
    sql += " ORDER BY p.created_at DESC"
    rows = db.query_all(sql, tuple(params))

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "Prediction ID", "Created at", "User", "Email", "Image file", "Modality",
        "Predicted class", "Confidence", "Classification", "Status", "Latency (ms)",
        "Model", "Model version",
    ])
    for row in rows:
        classification = "Abnormal" if row["is_abnormal"] == 1 else (
            "Normal" if row["is_abnormal"] == 0 else "Not summarised"
        )
        writer.writerow([
            row["id"], row["created_at"], _csv_safe(row["full_name"]), _csv_safe(row["email"]),
            _csv_safe(row["original_filename"]), row["modality"], _csv_safe(row["predicted_label"]),
            f"{float(row['confidence'] or 0):.4f}", classification, row["status"],
            row["latency_ms"], _csv_safe(row["model_name"]), _csv_safe(row["model_version"]),
        ])

    log_activity("admin", g.admin["id"], "analytics_export", f"Exported {len(rows)} predictions", client_ip())
    filename = f"medivision_predictions_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Notifications + settings
# ---------------------------------------------------------------------------

@bp.get("/notifications")
def notifications():
    rows = db.query_all(
        "SELECT * FROM notifications WHERE admin_only = 1 ORDER BY created_at DESC, id DESC LIMIT 100"
    )
    return render_template("admin/notifications.html", notifications=rows)


@bp.post("/notifications/<int:notification_id>/read")
def read_notification(notification_id: int):
    db.execute("UPDATE notifications SET is_read = 1 WHERE id = %s AND admin_only = 1", (notification_id,))
    return redirect(request.form.get("next") or url_for("admin.notifications"))


@bp.post("/notifications/read-all")
def read_all_notifications():
    db.execute("UPDATE notifications SET is_read = 1 WHERE admin_only = 1")
    flash("All administrator notifications marked as read.", "success")
    return redirect(url_for("admin.notifications"))


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    admin_id = g.admin["id"]
    current = _ensure_settings(admin_id)

    if request.method == "POST":
        action = request.form.get("action", "profile")

        if action == "profile":
            full_name = (request.form.get("full_name") or "").strip()
            email = (request.form.get("email") or "").strip().lower()
            phone = (request.form.get("phone") or "").strip()
            if len(full_name) < 2:
                flash("Enter your full name.", "danger")
            elif "@" not in email:
                flash("Enter a valid email address.", "danger")
            else:
                duplicate = db.query_one(
                    "SELECT id FROM admins WHERE email = %s AND id <> %s", (email, admin_id)
                )
                if duplicate:
                    flash("That email is already used by another administrator.", "danger")
                else:
                    db.update("admins", {"full_name": full_name[:120], "email": email[:190],
                                         "phone": phone[:30] or None}, "id = %s", (admin_id,))
                    log_activity("admin", admin_id, "profile_updated", "Administrator profile updated", client_ip())
                    flash("Administrator profile updated.", "success")
                    return redirect(url_for("admin.settings"))

        elif action == "password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")
            row = db.query_one("SELECT password_hash FROM admins WHERE id = %s", (admin_id,))
            if not row or not check_password_hash(row["password_hash"], current_password):
                flash("Your current password is incorrect.", "danger")
            elif len(new_password) < 10 or not any(c.isalpha() for c in new_password) or not any(
                c.isdigit() for c in new_password
            ):
                flash("New password must be 10+ characters with a letter and a number.", "danger")
            elif new_password != confirm:
                flash("The new passwords do not match.", "danger")
            else:
                db.update("admins", {"password_hash": generate_password_hash(new_password)}, "id = %s", (admin_id,))
                log_activity("admin", admin_id, "password_changed", "Administrator password updated", client_ip())
                flash("Administrator password updated.", "success")
                return redirect(url_for("admin.settings"))

        elif action == "preferences":
            threshold_raw = request.form.get("low_confidence_threshold", "0.6")
            try:
                threshold = float(threshold_raw)
            except ValueError:
                threshold = 0.6
            threshold = min(max(threshold, 0.05), 0.99)
            db.update(
                "admin_settings",
                {
                    "email_notifications": 1 if request.form.get("email_notifications") == "on" else 0,
                    "prediction_alerts": 1 if request.form.get("prediction_alerts") == "on" else 0,
                    "low_confidence_threshold": threshold,
                    "maintenance_note": (request.form.get("maintenance_note") or "")[:2000] or None,
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                "admin_id = %s",
                (admin_id,),
            )
            log_activity("admin", admin_id, "settings_updated", "Preferences updated", client_ip())
            flash("Preferences saved.", "success")
            return redirect(url_for("admin.settings"))

    admin = db.query_one("SELECT id, full_name, username, email, phone, created_at, last_login_at FROM admins WHERE id = %s",
                         (admin_id,))
    return render_template("admin/settings.html", admin=admin, settings=current)
