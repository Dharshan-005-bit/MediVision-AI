"""Small JSON endpoints used by the interface."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request, session

from .. import db
from ..chatbot import reply
from ..security import login_required

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.post("/chatbot")
@login_required
def chatbot():
    payload = request.get_json(silent=True) or {}
    message = (payload.get("message") or request.form.get("message") or "").strip()
    if len(message) > 600:
        message = message[:600]

    # Light per-session throttle so the assistant cannot be scripted in a loop.
    count = int(session.get("chatbot_hits", 0))
    if count > 200:
        return jsonify({
            "ok": False,
            "answer": "You have reached the message limit for this session. Start a new session to continue.",
        }), 429
    session["chatbot_hits"] = count + 1

    result = reply(message)
    return jsonify(
        {
            "ok": True,
            "answer": result["answer"],
            "suggestions": result["suggestions"],
            "intent": result["intent"],
        }
    )


@bp.get("/notifications/count")
@login_required
def notification_count():
    user_count = db.query_scalar(
        "SELECT COUNT(*) AS c FROM notifications WHERE user_id = %s AND is_read = 0",
        (g.user["id"],),
        0,
    )
    admin_count = 0
    if g.get("admin"):
        admin_count = db.query_scalar(
            "SELECT COUNT(*) AS c FROM notifications WHERE admin_only = 1 AND is_read = 0", (), 0
        )
    return jsonify({"ok": True, "user": int(user_count or 0), "admin": int(admin_count or 0)})
