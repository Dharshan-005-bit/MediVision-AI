"""Central configuration for MediVision AI.

Values come from environment variables (optionally loaded from a local
``.env`` file).  Every filesystem location used at runtime is defined here so
that the rest of the application never hard-codes a path.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    """Flask configuration object."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    DB_ENGINE = os.getenv("DB_ENGINE", "mysql").strip().lower()
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = _int("MYSQL_PORT", 3306)
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "root")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "medivision")
    SQLITE_PATH = Path(
        os.getenv("SQLITE_PATH", str(BASE_DIR / "database" / "medivision.sqlite3"))
    )
    if not SQLITE_PATH.is_absolute():
        SQLITE_PATH = BASE_DIR / SQLITE_PATH

    # ------------------------------------------------------------------
    # Filesystem layout
    # ------------------------------------------------------------------
    DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "instance")))
    if not DATA_DIR.is_absolute():
        DATA_DIR = BASE_DIR / DATA_DIR
    UPLOAD_DIR = DATA_DIR / "uploads"
    GENERATED_DIR = DATA_DIR / "generated"
    REPORT_DIR = DATA_DIR / "reports"
    DATASET_DIR = DATA_DIR / "datasets"
    MODEL_DIR = DATA_DIR / "models"
    SQL_DIR = BASE_DIR / "database"

    # ------------------------------------------------------------------
    # Uploads and sessions
    # ------------------------------------------------------------------
    MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 12)
    # Medical images are limited to MAX_UPLOAD_MB; dataset zips and model files
    # have their own (larger) limits. MAX_CONTENT_LENGTH is the request ceiling.
    IMAGE_MAX_BYTES = MAX_UPLOAD_MB * 1024 * 1024
    DATASET_MAX_MB = 200
    MODEL_MAX_MB = 200
    MAX_CONTENT_LENGTH = 260 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
    ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "BMP", "TIFF"}
    ALLOWED_MODEL_EXTENSIONS = {".keras", ".h5"}
    MIN_IMAGE_SIDE = 64
    MAX_IMAGE_SIDE = 4096

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    TEMPLATES_AUTO_RELOAD = os.getenv("FLASK_ENV", "production") != "production"
    JSON_SORT_KEYS = False

    # ------------------------------------------------------------------
    # Machine learning
    # ------------------------------------------------------------------
    # Confidence below which a user notification is flagged for review.
    LOW_CONFIDENCE_THRESHOLD = 0.60
    TRAINING_MAX_EPOCHS = 40
    TRAINING_DEFAULT_IMAGE_SIZE = 128

    @classmethod
    def ensure_directories(cls) -> None:
        for folder in (
            cls.DATA_DIR,
            cls.UPLOAD_DIR,
            cls.GENERATED_DIR,
            cls.REPORT_DIR,
            cls.DATASET_DIR,
            cls.MODEL_DIR,
        ):
            Path(folder).mkdir(parents=True, exist_ok=True)
