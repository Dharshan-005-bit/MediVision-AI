"""MediVision AI application factory."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from config import Config

from . import db
from .security import get_csrf_token, validate_csrf
from .utils import format_datetime, human_size, loads_json, resolve_path, time_ago


def _ensure_storage(app: Flask) -> None:
    for key in ("DATA_DIR", "UPLOAD_DIR", "GENERATED_DIR", "REPORT_DIR", "DATASET_DIR", "MODEL_DIR"):
        Path(app.config[key]).mkdir(parents=True, exist_ok=True)
    Path(app.config["SQLITE_PATH"]).parent.mkdir(parents=True, exist_ok=True)


def create_app(config_object=None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_object:
        if isinstance(config_object, dict):
            app.config.update(config_object)
        else:
            app.config.from_object(config_object)

    _ensure_storage(app)
    app.logger.setLevel(logging.INFO)

    # Import blueprints inside the factory to keep import order predictable.
    from .views.admin import bp as admin_bp
    from .views.api import bp as api_bp
    from .views.auth import bp as auth_bp
    from .views.user import bp as user_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    # ------------------------------------------------------------------
    # Session / identity
    # ------------------------------------------------------------------
    @app.before_request
    def load_identity():
        validate_csrf()
        session.permanent = True
        g.user = None
        g.admin = None

        user_id = session.get("user_id")
        if user_id:
            row = db.query_one(
                "SELECT id, full_name, email, phone, date_of_birth, gender, is_active, "
                "created_at, last_login_at FROM users WHERE id = %s",
                (user_id,),
            )
            if row and row.get("is_active"):
                g.user = row
            else:
                session.pop("user_id", None)

        admin_id = session.get("admin_id")
        if admin_id:
            row = db.query_one(
                "SELECT id, full_name, username, email, phone, is_active, created_at, "
                "last_login_at FROM admins WHERE id = %s",
                (admin_id,),
            )
            if row and row.get("is_active"):
                g.admin = row
            else:
                session.pop("admin_id", None)

    # ------------------------------------------------------------------
    # Template helpers
    # ------------------------------------------------------------------
    @app.context_processor
    def inject_globals():
        from .ml.modalities import MODALITIES

        user_notifications = 0
        admin_notifications = 0
        try:
            if g.get("user"):
                user_notifications = db.query_scalar(
                    "SELECT COUNT(*) AS c FROM notifications WHERE user_id = %s AND is_read = 0",
                    (g.user["id"],),
                    0,
                ) or 0
            if g.get("admin"):
                admin_notifications = db.query_scalar(
                    "SELECT COUNT(*) AS c FROM notifications WHERE admin_only = 1 AND is_read = 0",
                    (),
                    0,
                ) or 0
        except Exception:  # database unavailable while rendering an error page
            pass
        return {
            "app_name": "MediVision AI",
            "app_tagline": "Intelligent Medical Image Diagnosis Assistant",
            "current_user": g.get("user"),
            "current_admin": g.get("admin"),
            "csrf_token": get_csrf_token(),
            "modalities": MODALITIES,
            "unread_notifications": user_notifications,
            "unread_admin_notifications": admin_notifications,
            "current_year": datetime.now().year,
            "medical_disclaimer": (
                "MediVision AI is an AI decision-support and research tool. "
                "Predictions are not a medical diagnosis and must never replace "
                "evaluation by a qualified clinician."
            ),
        }

    app.jinja_env.filters["dt"] = format_datetime
    app.jinja_env.filters["timeago"] = time_ago
    app.jinja_env.filters["human_size"] = human_size
    app.jinja_env.filters["fromjson"] = loads_json

    @app.template_filter("pct")
    def _pct(value, digits: int = 1):
        try:
            return f"{float(value) * 100:.{digits}f}%"
        except (TypeError, ValueError):
            return "—"

    @app.template_filter("score_pct")
    def _score_pct(value):
        try:
            return f"{float(value) * 100:.2f}"
        except (TypeError, ValueError):
            return "0"

    @app.template_filter("modality_label")
    def _modality_label(key):
        from .ml.modalities import modality_label

        return modality_label(key)

    # ------------------------------------------------------------------
    # Health + error handling
    # ------------------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        ok, detail = db.healthcheck()
        return jsonify({"ok": ok, "database": detail, "engine": app.config["DB_ENGINE"]}), (200 if ok else 503)

    @app.route("/")
    def index():
        if g.get("user"):
            return redirect(url_for("user.dashboard"))
        if g.get("admin"):
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("auth.login"))

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline' "
            "https://cdn.jsdelivr.net; script-src 'self' https://cdn.jsdelivr.net; "
            "font-src 'self' data:; connect-src 'self'; frame-ancestors 'self'",
        )
        if request.path.startswith("/api/") or request.path.startswith("/admin/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        if request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": error.description}), error.code
        messages = {
            400: "The request could not be processed.",
            403: "You do not have access to this resource.",
            404: "We could not find that page.",
            413: "That file is too large for upload.",
        }
        return (
            render_template(
                "errors/error.html",
                code=error.code,
                title=error.name,
                message=error.description or messages.get(error.code, "Something went wrong."),
            ),
            error.code,
        )

    @app.errorhandler(db.DatabaseError)
    def handle_db_error(error: db.DatabaseError):
        app.logger.exception("Database error")
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Database unavailable."}), 503
        return (
            render_template(
                "errors/error.html",
                code=503,
                title="Database unavailable",
                message=(
                    "MediVision AI cannot use its database. Make sure the MySQL 8 "
                    "service is running, then set DB_ENGINE=mysql, MYSQL_HOST=localhost, "
                    "MYSQL_PORT=3306, MYSQL_USER=root, MYSQL_PASSWORD=root and "
                    "MYSQL_DATABASE=medivision in the project .env file. Create the "
                    "database tables first with `python scripts/init_db.py`, then "
                    "create the default login accounts with `python scripts/seed.py`. "
                    "If you are using SQLite instead, set DB_ENGINE=sqlite."
                ),
            ),
            503,
        )

    @app.errorhandler(500)
    def handle_server_error(error):
        app.logger.exception("Unhandled server error during %s %s", request.method, request.path)
        if request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "ok": False,
                "error": "The server encountered an unexpected error while processing this analysis. "
                         "Check the Flask terminal for the full traceback."
            }), 500
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Unexpected error",
                message="An unexpected error occurred. The incident has been logged.",
            ),
            500,
        )

    return app
