"""User-facing authentication routes."""

from __future__ import annotations

import re
from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db
from ..security import clear_login_attempts, login_blocked, record_failed_login
from ..utils import client_ip, log_activity, notify, safe_redirect_target

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
DUMMY_HASH = generate_password_hash("medivision-dummy-password")
GENDERS = {"male", "female", "other", "prefer_not_to_say"}


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user"):
        return redirect(url_for("user.dashboard"))

    form = {}
    errors: list[str] = []

    if request.method == "POST":
        form = {
            "full_name": request.form.get("full_name", "").strip(),
            "email": request.form.get("email", "").strip().lower(),
            "phone": request.form.get("phone", "").strip(),
            "date_of_birth": request.form.get("date_of_birth", "").strip(),
            "gender": request.form.get("gender", "").strip(),
        }
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if len(form["full_name"]) < 2:
            errors.append("Enter your full name (at least 2 characters).")
        if not EMAIL_RE.match(form["email"]):
            errors.append("Enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        elif not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            errors.append("Password must contain at least one letter and one number.")
        if password != confirm:
            errors.append("The passwords do not match.")
        if form["gender"] and form["gender"] not in GENDERS:
            errors.append("Choose a valid gender option.")
        if form["date_of_birth"]:
            try:
                datetime.strptime(form["date_of_birth"], "%Y-%m-%d")
            except ValueError:
                errors.append("Date of birth must be a valid date.")
        if request.form.get("accept_terms") != "on":
            errors.append("Please confirm that you understand MediVision AI is not a diagnostic device.")

        if not errors:
            existing = db.query_one("SELECT id FROM users WHERE email = %s", (form["email"],))
            if existing:
                errors.append("An account with this email already exists. Try signing in instead.")

        if not errors:
            user_id = db.insert(
                "users",
                {
                    "full_name": form["full_name"][:120],
                    "email": form["email"][:190],
                    "password_hash": generate_password_hash(password),
                    "phone": form["phone"][:30] or None,
                    "date_of_birth": form["date_of_birth"] or None,
                    "gender": form["gender"] or None,
                    "is_active": 1,
                },
            )
            notify(
                "Welcome to MediVision AI",
                "Your account is ready. Upload a medical image to run your first analysis, "
                "and remember that every result needs review by a qualified clinician.",
                user_id=user_id,
                type_="success",
                link="/dashboard",
            )
            log_activity("user", user_id, "register", f"New account {form['email']}", client_ip())

            session.clear()
            session["user_id"] = user_id
            flash("Account created. Welcome to MediVision AI.", "success")
            return redirect(url_for("user.dashboard"))

        for message in errors:
            flash(message, "danger")

    return render_template("auth/register.html", form=form, genders=GENDERS)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        return redirect(url_for("user.dashboard"))

    next_target = safe_redirect_target(request.args.get("next") or request.form.get("next"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        throttle_key = f"user:{client_ip()}:{email}"

        if login_blocked(throttle_key):
            flash("Too many failed attempts. Wait a few minutes before trying again.", "danger")
            return render_template("auth/login.html", email=email, next_target=next_target), 429

        if not email or not password:
            flash("Enter your email and password.", "warning")
            return render_template("auth/login.html", email=email, next_target=next_target)

        row = db.query_one("SELECT * FROM users WHERE email = %s", (email,))
        if not row:
            check_password_hash(DUMMY_HASH, password)  # equalise timing
            record_failed_login(throttle_key)
            flash("Incorrect email or password.", "danger")
            return render_template("auth/login.html", email=email, next_target=next_target), 401

        if not check_password_hash(row["password_hash"], password):
            record_failed_login(throttle_key)
            log_activity("user", row["id"], "login_failed", "Incorrect password", client_ip())
            flash("Incorrect email or password.", "danger")
            return render_template("auth/login.html", email=email, next_target=next_target), 401

        if not row["is_active"]:
            flash("This account has been deactivated. Contact an administrator.", "warning")
            return render_template("auth/login.html", email=email, next_target=next_target), 403

        clear_login_attempts(throttle_key)
        db.update("users", {"last_login_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, "id = %s", (row["id"],))
        session.clear()
        session["user_id"] = row["id"]
        log_activity("user", row["id"], "login", "Signed in", client_ip())
        flash(f"Welcome back, {row['full_name'].split()[0]}.", "success")
        return redirect(next_target or url_for("user.dashboard"))

    return render_template("auth/login.html", email=email, next_target=next_target)


@bp.post("/logout")
def logout():
    user = g.get("user")
    if user:
        log_activity("user", user["id"], "logout", "Signed out", client_ip())
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
