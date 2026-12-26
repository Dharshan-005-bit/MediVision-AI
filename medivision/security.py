"""Authentication guards, CSRF protection and simple login throttling."""

from __future__ import annotations

import secrets
import threading
import time
from functools import wraps

from flask import abort, flash, g, jsonify, redirect, request, session, url_for

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}

# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------

def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> None:
    if request.method in SAFE_METHODS:
        return
    expected = session.get("_csrf_token")
    supplied = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRF-Token")
        or (request.get_json(silent=True) or {}).get("csrf_token")
    )
    if not expected or not supplied or not secrets.compare_digest(str(expected), str(supplied)):
        message = "Your session expired or the security token was missing. Reload the page and try again."
        if request.path.startswith("/api/"):
            abort(400, description=message)
        abort(400, description=message)


# ---------------------------------------------------------------------------
# Decorators
# ---------------------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.get("user"):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Administrator session required."}), 401
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("admin.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# Login throttling (in-process; use Redis in a multi-instance deployment)
# ---------------------------------------------------------------------------

_ATTEMPTS: dict[str, list[float]] = {}
_LOCK = threading.Lock()


def _recent(key: str, window: int) -> list[float]:
    now = time.time()
    with _LOCK:
        entries = [t for t in _ATTEMPTS.get(key, []) if now - t < window]
        _ATTEMPTS[key] = entries
    return entries


def login_blocked(key: str, limit: int = 6, window: int = 600) -> bool:
    return len(_recent(key, window)) >= limit


def record_failed_login(key: str) -> None:
    with _LOCK:
        _ATTEMPTS.setdefault(key, []).append(time.time())


def clear_login_attempts(key: str) -> None:
    with _LOCK:
        _ATTEMPTS.pop(key, None)
