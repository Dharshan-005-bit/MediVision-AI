"""Shared helpers: path safety, activity logging, notifications, formatting."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from flask import current_app
from werkzeug.utils import secure_filename

from config import BASE_DIR

from . import db

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def resolve_path(stored: str | Path | None) -> Path | None:
    """Resolve a DB-stored path (relative to project root or absolute)."""
    if not stored:
        return None
    path = Path(stored)
    return path if path.is_absolute() else (BASE_DIR / path)


def relative_path(path: str | Path) -> str:
    """Store paths relative to the project root when possible."""
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(BASE_DIR))
    except ValueError:
        return str(resolved)


def path_within(base: str | Path, candidate: str | Path) -> bool:
    base_resolved = Path(base).resolve()
    try:
        Path(candidate).resolve().relative_to(base_resolved)
        return True
    except (ValueError, OSError):
        return False


def unique_filename(original: str, prefix: str = "") -> str:
    """Generate a collision-free, filesystem-safe name keeping the suffix."""
    safe = secure_filename(original or "image")
    suffix = Path(safe).suffix.lower() or ".png"
    stem = Path(safe).stem[:40] or "file"
    token = uuid.uuid4().hex
    return f"{prefix}{stem}_{token}{suffix}"


def sanitize_folder_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    return cleaned[:60] or "item"


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def human_size(num_bytes) -> str:
    try:
        value = float(num_bytes or 0)
    except (TypeError, ValueError):
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def to_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        cleaned = value.replace("Z", "").strip()
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(cleaned, fmt)
            except ValueError:
                continue
    return None


def format_datetime(value, fmt: str = "%d %b %Y, %H:%M") -> str:
    parsed = to_datetime(value)
    return parsed.strftime(fmt) if parsed else "—"


def time_ago(value) -> str:
    parsed = to_datetime(value)
    if not parsed:
        return "—"
    now = datetime.now(parsed.tzinfo) if parsed.tzinfo else datetime.now()
    delta = now - parsed
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 604800:
        return f"{seconds // 86400} d ago"
    return parsed.strftime("%d %b %Y")


def json_safe(value):
    """Recursively convert DB values into JSON-serialisable primitives."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def loads_json(raw, default=None):
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def dumps_json(value) -> str:
    return json.dumps(json_safe(value), separators=(",", ":"))


# ---------------------------------------------------------------------------
# Audit trail and notifications
# ---------------------------------------------------------------------------

def log_activity(actor_type: str, actor_id, action: str, details: str = "", ip: str | None = None) -> None:
    """Best-effort audit entry; never breaks the request that triggered it."""
    try:
        db.insert(
            "activity_logs",
            {
                "actor_type": actor_type,
                "actor_id": actor_id,
                "action": action[:80],
                "details": (details or "")[:500],
                "ip_address": (ip or "")[:45] or None,
            },
        )
    except Exception:  # pragma: no cover - logging must not fail a request
        current_app.logger.exception("Could not write activity log")


def notify(title: str, message: str, *, user_id=None, admin_only=False, type_: str = "info", link=None) -> None:
    try:
        db.insert(
            "notifications",
            {
                "user_id": user_id,
                "admin_only": 1 if admin_only else 0,
                "title": title[:150],
                "message": message[:500],
                "type": type_,
                "link": link,
                "is_read": 0,
            },
        )
    except Exception:  # pragma: no cover
        current_app.logger.exception("Could not create notification")


def safe_redirect_target(target: str | None) -> str | None:
    """Only allow same-site, absolute-path redirects (prevents open redirects)."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


def client_ip() -> str:
    from flask import request

    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or ""


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------

def paginate(sql: str, params=(), page: int = 1, per_page: int = 10) -> dict:
    """Wrap a SELECT with LIMIT/OFFSET and return page metadata."""
    page = max(1, int(page or 1))
    per_page = max(1, min(100, int(per_page or 10)))
    total = int(db.query_scalar(f"SELECT COUNT(*) AS total FROM ({sql}) AS sub", params, 0) or 0)
    offset = (page - 1) * per_page
    rows = db.query_all(f"{sql} LIMIT %s OFFSET %s", tuple(params) + (per_page, offset))
    pages = max(1, (total + per_page - 1) // per_page)
    return {
        "rows": rows,
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": pages,
        "has_prev": page > 1,
        "has_next": page < pages,
    }
