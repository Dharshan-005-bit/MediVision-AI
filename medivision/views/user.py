"""Patient / researcher facing routes."""

from __future__ import annotations

from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint,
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
from ..ml.inference import InferenceError, analyze_and_store, get_active_model
from ..ml.modalities import MODALITIES, is_valid_modality
from ..reports import ReportError, generate_and_store_report
from ..security import login_required
from ..uploads import UploadValidationError, delete_stored_file, validate_and_store
from ..utils import (
    client_ip,
    dumps_json,
    format_datetime,
    human_size,
    loads_json,
    log_activity,
    notify,
    paginate,
    relative_path,
    resolve_path,
)

bp = Blueprint("user", __name__)

GENDERS = {"male", "female", "other", "prefer_not_to_say"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _media_guard(view):
    """Allow authenticated users *or* administrators to fetch stored media."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not (g.get("user") or g.get("admin")):
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def _prediction_for_user(prediction_id: int, user_id: int) -> dict | None:
    return db.query_one(
        "SELECT p.*, i.original_filename, i.width, i.height, i.file_size, "
        "i.mime_type, i.uploaded_at AS image_uploaded_at, i.file_path AS image_file_path, "
        "m.name AS model_name, m.version AS model_version, m.architecture, m.is_demo "
        "FROM predictions p "
        "JOIN medical_images i ON i.id = p.image_id "
        "LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE p.id = %s AND p.user_id = %s",
        (prediction_id, user_id),
    )


def _can_access_image(image: dict) -> bool:
    if g.get("admin"):
        return True
    user = g.get("user")
    return bool(user and int(image["user_id"]) == int(user["id"]))


def _delete_analysis_files(prediction: dict) -> None:
    """Remove generated artefacts belonging to one prediction."""
    delete_stored_file(prediction.get("gradcam_heatmap_path"))
    delete_stored_file(prediction.get("gradcam_overlay_path"))
    reports = db.query_all("SELECT file_path FROM reports WHERE prediction_id = %s", (prediction["id"],))
    for report in reports:
        delete_stored_file(report["file_path"])


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@bp.get("/dashboard")
@login_required
def dashboard():
    user = g.user
    uid = user["id"]
    stats = db.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM medical_images WHERE user_id = %s AND is_deleted = 0) AS images, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s AND status = 'completed') AS completed, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s AND status = 'failed') AS failed, "
        "(SELECT AVG(confidence) FROM predictions WHERE user_id = %s AND status = 'completed') AS avg_confidence, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s AND status = 'completed' AND is_abnormal = 1) AS abnormal, "
        "(SELECT COUNT(*) FROM reports WHERE user_id = %s) AS reports",
        (uid, uid, uid, uid, uid, uid),
    ) or {}

    recent = db.query_all(
        "SELECT p.id, p.image_id, p.modality, p.predicted_label, p.confidence, p.status, p.is_abnormal, "
        "p.created_at, p.latency_ms, i.original_filename "
        "FROM predictions p JOIN medical_images i ON i.id = p.image_id "
        "WHERE p.user_id = %s ORDER BY p.created_at DESC, p.id DESC LIMIT 6",
        (uid,),
    )

    modality_rows = db.query_all(
        "SELECT modality, COUNT(*) AS total FROM predictions WHERE user_id = %s GROUP BY modality",
        (uid,),
    )
    modality_counts = {m: 0 for m in MODALITIES}
    for row in modality_rows:
        modality_counts[row["modality"]] = int(row["total"])

    trend = db.query_all(
        "SELECT created_at, confidence, predicted_label FROM predictions "
        "WHERE user_id = %s AND status = 'completed' ORDER BY created_at DESC, id DESC LIMIT 10",
        (uid,),
    )
    trend = list(reversed(trend))

    active = db.query_all("SELECT * FROM ai_models WHERE is_active = 1")
    active_models = {row["modality"]: row for row in active}

    notifications = db.query_all(
        "SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT 5",
        (uid,),
    )

    charts = {
        "modality": {
            "type": "doughnut",
            "labels": [MODALITIES[k]["label"] for k in MODALITIES],
            "values": [modality_counts[k] for k in MODALITIES],
        },
        "trend": {
            "type": "line",
            "labels": [format_datetime(r["created_at"], "%d %b") for r in trend],
            "values": [round(float(r["confidence"] or 0) * 100, 2) for r in trend],
            "label": "Confidence %",
        },
        "classification": {
            "type": "bar",
            "labels": ["Normal", "Abnormal"],
            "values": [
                max(int(stats.get("completed") or 0) - int(stats.get("abnormal") or 0), 0),
                int(stats.get("abnormal") or 0),
            ],
        },
    }

    return render_template(
        "user/dashboard.html",
        stats=stats,
        recent=recent,
        active_models=active_models,
        notifications=notifications,
        charts=charts,
        modalities=MODALITIES,
    )


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

@bp.get("/analyze")
@login_required
def analyze():
    active = {row["modality"]: row for row in db.query_all("SELECT * FROM ai_models WHERE is_active = 1")}
    return render_template(
        "user/analyze.html",
        active_models=active,
        max_mb=current_app.config["MAX_UPLOAD_MB"],
    )


@bp.post("/analyze")
@login_required
def analyze_submit():
    uid = g.user["id"]
    modality = (request.form.get("modality") or "").strip().lower()
    upload = request.files.get("image")

    try:
        meta = validate_and_store(upload, uid, modality)
    except UploadValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 422

    image_id = db.insert("medical_images", {**meta, "user_id": uid})
    image_row = db.query_one("SELECT * FROM medical_images WHERE id = %s", (image_id,))
    log_activity(
        "user", uid, "image_upload", f"Image #{image_id} ({modality}) uploaded", client_ip()
    )

    try:
        prediction_id = analyze_and_store(image_row, uid)
    except InferenceError as exc:
        notify(
            "Analysis failed",
            f"Your {MODALITIES.get(modality, {}).get('label', modality)} image could not be analysed: {str(exc)[:200]}",
            user_id=uid,
            type_="danger",
            link="/history",
        )
        log_activity("user", uid, "prediction_failed", f"Image #{image_id}: {exc}", client_ip())
        notify(
            "Failed prediction",
            f"User #{uid} analysis failed for image #{image_id}: {str(exc)[:160]}",
            admin_only=True,
            type_="warning",
            link=f"/admin/predictions?status=failed",
        )
        return (
            jsonify(
                {
                    "ok": False,
                    "error": str(exc),
                    "history_url": url_for("user.history"),
                }
            ),
            503,
        )
    except Exception as exc:
        # Never let an unexpected inference/database exception become an HTML
        # error page for the AJAX client. Keep the full traceback in the Flask
        # terminal so the root cause can be diagnosed without exposing secrets.
        current_app.logger.exception(
            "Unexpected analysis failure for user_id=%s image_id=%s modality=%s",
            uid, image_id, modality,
        )
        return jsonify({
            "ok": False,
            "error": (
                f"Analysis failed inside the server ({type(exc).__name__}). "
                "Read the Flask terminal traceback for the exact cause. "
                "No diagnosis was generated."
            ),
            "history_url": url_for("user.history"),
        }), 500

    prediction = db.query_one("SELECT * FROM predictions WHERE id = %s", (prediction_id,))
    confidence = float(prediction.get("confidence") or 0)
    label = prediction.get("predicted_label")
    notify(
        "Analysis complete",
        f"Your {MODALITIES.get(modality, {}).get('label', modality)} image was analysed: "
        f"predicted “{label}” with {confidence * 100:.1f}% model confidence. "
        "Review it with a qualified clinician.",
        user_id=uid,
        type_="success",
        link=url_for("user.analysis_detail", prediction_id=prediction_id),
    )
    if confidence < float(current_app.config["LOW_CONFIDENCE_THRESHOLD"]):
        notify(
            "Low-confidence result",
            f"Model confidence for analysis #{prediction_id} was {confidence * 100:.1f}%. "
            "Low-confidence predictions should be interpreted with particular caution.",
            user_id=uid,
            type_="warning",
            link=url_for("user.analysis_detail", prediction_id=prediction_id),
        )
    log_activity(
        "user", uid, "prediction_completed",
        f"Prediction #{prediction_id} — {label} ({confidence:.3f})", client_ip(),
    )
    notify(
        "New prediction",
        f"{g.user['full_name']} ran a {modality.upper()} analysis: {label} ({confidence * 100:.1f}%).",
        admin_only=True,
        type_="info",
        link=f"/admin/predictions/{prediction_id}",
    )

    return jsonify({"ok": True, "redirect": url_for("user.analysis_detail", prediction_id=prediction_id)})


@bp.get("/analysis/<int:prediction_id>")
@login_required
def analysis_detail(prediction_id: int):
    prediction = _prediction_for_user(prediction_id, g.user["id"])
    if not prediction:
        abort(404)
    scores = loads_json(prediction.get("class_scores_json"), {}) or {}
    rows = sorted(
        zip(scores.get("labels", []), scores.get("scores", [])),
        key=lambda pair: pair[1],
        reverse=True,
    )
    report = db.query_one(
        "SELECT id, generated_at, file_size FROM reports WHERE prediction_id = %s ORDER BY id DESC LIMIT 1",
        (prediction_id,),
    )
    return render_template(
        "user/analysis.html",
        p=prediction,
        class_rows=rows,
        report=report,
        modality=MODALITIES.get(prediction["modality"], {}),
    )


@bp.post("/analysis/<int:prediction_id>/delete")
@login_required
def delete_analysis(prediction_id: int):
    prediction = _prediction_for_user(prediction_id, g.user["id"])
    if not prediction:
        abort(404)

    image_id = prediction["image_id"]
    _delete_analysis_files(prediction)
    db.execute("DELETE FROM predictions WHERE id = %s AND user_id = %s", (prediction_id, g.user["id"]))

    remaining = db.query_scalar(
        "SELECT COUNT(*) AS c FROM predictions WHERE image_id = %s", (image_id,), 0
    )
    if not remaining:
        image = db.query_one("SELECT file_path FROM medical_images WHERE id = %s", (image_id,))
        db.execute("DELETE FROM medical_images WHERE id = %s AND user_id = %s", (image_id, g.user["id"]))
        if image:
            delete_stored_file(image["file_path"])

    log_activity("user", g.user["id"], "analysis_deleted", f"Prediction #{prediction_id} deleted", client_ip())
    flash("Analysis and its stored files were deleted.", "success")
    return redirect(url_for("user.history"))


@bp.get("/analysis/<int:prediction_id>/report")
@login_required
def download_report(prediction_id: int):
    prediction = _prediction_for_user(prediction_id, g.user["id"])
    if not prediction:
        abort(404)
    if prediction["status"] != "completed":
        flash("A report can only be generated for a completed analysis.", "warning")
        return redirect(url_for("user.analysis_detail", prediction_id=prediction_id))
    try:
        path, _ = generate_and_store_report(prediction_id, g.user["id"])
    except ReportError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("user.analysis_detail", prediction_id=prediction_id))
    log_activity("user", g.user["id"], "report_download", f"Report for prediction #{prediction_id}", client_ip())
    return send_file(
        path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"MediVision_report_{prediction_id}.pdf",
        conditional=True,
    )


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

@bp.get("/history")
@login_required
def history():
    uid = g.user["id"]
    modality = (request.args.get("modality") or "").strip().lower()
    status = (request.args.get("status") or "").strip().lower()
    page = request.args.get("page", 1, type=int)

    sql = (
        "SELECT p.*, i.original_filename, m.name AS model_name, m.version AS model_version "
        "FROM predictions p "
        "JOIN medical_images i ON i.id = p.image_id "
        "LEFT JOIN ai_models m ON m.id = p.model_id "
        "WHERE p.user_id = %s"
    )
    params: list = [uid]
    if is_valid_modality(modality):
        sql += " AND p.modality = %s"
        params.append(modality)
    if status in {"completed", "failed"}:
        sql += " AND p.status = %s"
        params.append(status)
    sql += " ORDER BY p.created_at DESC, p.id DESC"

    result = paginate(sql, tuple(params), page=page, per_page=8)
    filters = {"modality": modality, "status": status}
    return render_template("user/history.html", result=result, filters=filters, modalities=MODALITIES)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    uid = g.user["id"]
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        dob = request.form.get("date_of_birth", "").strip()
        gender = request.form.get("gender", "").strip()

        errors = []
        if len(full_name) < 2:
            errors.append("Enter your full name.")
        if phone and (len(phone) > 30 or not all(c.isdigit() or c in " +-()" for c in phone)):
            errors.append("Enter a valid phone number.")
        if dob:
            try:
                datetime.strptime(dob, "%Y-%m-%d")
            except ValueError:
                errors.append("Date of birth must be a valid date.")
        if gender and gender not in GENDERS:
            errors.append("Choose a valid gender option.")

        if errors:
            for message in errors:
                flash(message, "danger")
        else:
            db.update(
                "users",
                {
                    "full_name": full_name[:120],
                    "phone": phone[:30] or None,
                    "date_of_birth": dob or None,
                    "gender": gender or None,
                },
                "id = %s",
                (uid,),
            )
            log_activity("user", uid, "profile_updated", "Profile details updated", client_ip())
            flash("Profile updated.", "success")
            return redirect(url_for("user.profile"))

    user = db.query_one(
        "SELECT id, full_name, email, phone, date_of_birth, gender, created_at, last_login_at "
        "FROM users WHERE id = %s",
        (uid,),
    )
    stats = db.query_one(
        "SELECT (SELECT COUNT(*) FROM medical_images WHERE user_id = %s) AS images, "
        "(SELECT COUNT(*) FROM predictions WHERE user_id = %s) AS predictions, "
        "(SELECT COUNT(*) FROM reports WHERE user_id = %s) AS reports",
        (uid, uid, uid),
    )
    return render_template("user/profile.html", profile=user, stats=stats, genders=GENDERS)


@bp.post("/profile/password")
@login_required
def change_password():
    uid = g.user["id"]
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    row = db.query_one("SELECT password_hash FROM users WHERE id = %s", (uid,))
    if not row or not check_password_hash(row["password_hash"], current):
        flash("Your current password is incorrect.", "danger")
        return redirect(url_for("user.profile"))
    if len(new) < 8 or not any(c.isalpha() for c in new) or not any(c.isdigit() for c in new):
        flash("New password must be at least 8 characters and include a letter and a number.", "danger")
        return redirect(url_for("user.profile"))
    if new != confirm:
        flash("The new passwords do not match.", "danger")
        return redirect(url_for("user.profile"))
    if new == current:
        flash("Choose a password different from your current one.", "warning")
        return redirect(url_for("user.profile"))

    db.update("users", {"password_hash": generate_password_hash(new)}, "id = %s", (uid,))
    log_activity("user", uid, "password_changed", "Password updated", client_ip())
    flash("Password updated.", "success")
    return redirect(url_for("user.profile"))


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

@bp.get("/notifications")
@login_required
def notifications():
    rows = db.query_all(
        "SELECT * FROM notifications WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT 100",
        (g.user["id"],),
    )
    return render_template("user/notifications.html", notifications=rows)


@bp.post("/notifications/<int:notification_id>/read")
@login_required
def mark_notification_read(notification_id: int):
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE id = %s AND user_id = %s",
        (notification_id, g.user["id"]),
    )
    return redirect(request.form.get("next") or url_for("user.notifications"))


@bp.get("/assistant")
@login_required
def chatbot():
    from ..chatbot import SUGGESTIONS

    return render_template("user/chatbot.html", suggestions=SUGGESTIONS)


@bp.post("/notifications/read-all")
@login_required
def mark_all_read():
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = %s", (g.user["id"],))
    flash("All notifications marked as read.", "success")
    return redirect(url_for("user.notifications"))


# ---------------------------------------------------------------------------
# Authenticated media delivery (images live outside the web root)
# ---------------------------------------------------------------------------

@bp.get("/media/image/<int:image_id>")
@_media_guard
def media_image(image_id: int):
    image = db.query_one("SELECT * FROM medical_images WHERE id = %s", (image_id,))
    if not image:
        abort(404)
    if not _can_access_image(image):
        abort(403)
    path = resolve_path(image["file_path"])
    if not path or not Path(path).exists():
        abort(404)
    return send_file(path, mimetype=image["mime_type"], conditional=True, max_age=0)


@bp.get("/media/prediction/<int:prediction_id>/<kind>")
@_media_guard
def media_prediction_art(prediction_id: int, kind: str):
    if kind not in {"heatmap", "overlay"}:
        abort(404)
    prediction = db.query_one("SELECT * FROM predictions WHERE id = %s", (prediction_id,))
    if not prediction:
        abort(404)
    if not g.get("admin"):
        user = g.get("user")
        if not user or int(prediction["user_id"]) != int(user["id"]):
            abort(403)
    stored = (
        prediction["gradcam_heatmap_path"] if kind == "heatmap" else prediction["gradcam_overlay_path"]
    )
    path = resolve_path(stored)
    if not path or not Path(path).exists():
        abort(404)
    return send_file(path, mimetype="image/png", conditional=True, max_age=0)
