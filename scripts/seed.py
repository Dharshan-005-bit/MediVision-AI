#!/usr/bin/env python3
"""Insert baseline data: an administrator, a demo user and welcome notifications.

Usage:
    python scripts/seed.py

Default credentials (change them immediately after first sign-in):
    Administrator   username: admin                 password: Admin@12345
    Patient account email:    user@medivision.ai    password: User@12345
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from werkzeug.security import generate_password_hash  # noqa: E402

from medivision import create_app  # noqa: E402
from medivision import db  # noqa: E402
from medivision.utils import log_activity, notify  # noqa: E402

ADMIN = {
    "full_name": "System Administrator",
    "username": "admin",
    "email": "admin@medivision.ai",
    "password": "Admin@12345",
}
USER = {
    "full_name": "Demo Patient",
    "email": "user@medivision.ai",
    "password": "User@12345",
}


def seed_database(app) -> dict:
    """Create the default accounts if they do not already exist."""
    summary = {"admin_created": False, "user_created": False}
    with app.app_context():
        admin = db.query_one("SELECT id FROM admins WHERE username = %s", (ADMIN["username"],))
        if not admin:
            admin_id = db.insert(
                "admins",
                {
                    "full_name": ADMIN["full_name"],
                    "username": ADMIN["username"],
                    "email": ADMIN["email"],
                    "password_hash": generate_password_hash(ADMIN["password"]),
                    "is_active": 1,
                },
            )
            summary["admin_created"] = True
            db.insert(
                "admin_settings",
                {
                    "admin_id": admin_id,
                    "email_notifications": 1,
                    "prediction_alerts": 1,
                    "low_confidence_threshold": 0.6,
                    "maintenance_note": "Initial installation.",
                },
            )
            log_activity("admin", admin_id, "admin_seeded", "Default administrator created")
            notify(
                "Welcome to the admin console",
                "Start by uploading or training a model for each modality, then activate it so users "
                "can run analyses.",
                admin_only=True,
                type_="info",
                link="/admin/models",
            )
        else:
            admin_id = int(admin["id"])

        user = db.query_one("SELECT id FROM users WHERE email = %s", (USER["email"],))
        if not user:
            user_id = db.insert(
                "users",
                {
                    "full_name": USER["full_name"],
                    "email": USER["email"],
                    "password_hash": generate_password_hash(USER["password"]),
                    "is_active": 1,
                },
            )
            summary["user_created"] = True
            notify(
                "Welcome to MediVision AI",
                "Upload a CT, chest X-ray, brain MRI or skin image to run an explainable analysis. "
                "Every result is decision support and must be reviewed by a clinician.",
                user_id=user_id,
                type_="success",
                link="/analyze",
            )
            log_activity("user", user_id, "user_seeded", "Demo patient account created")

        summary["admin_id"] = int(admin_id)
        summary["user_email"] = USER["email"]
    return summary


def main() -> int:
    app = create_app()
    try:
        summary = seed_database(app)
    except Exception as exc:
        print(f"Seeding failed: {exc}")
        print("Have you run `python scripts/init_db.py` first?")
        return 1

    print("Seed complete.")
    if summary.get("admin_created"):
        print(f"  Administrator created → username: {ADMIN['username']} / password: {ADMIN['password']}")
    else:
        print("  Administrator already existed (unchanged).")
    if summary.get("user_created"):
        print(f"  Patient account created → {USER['email']} / {USER['password']}")
    else:
        print("  Demo patient account already existed (unchanged).")
    print("Change these passwords after signing in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
