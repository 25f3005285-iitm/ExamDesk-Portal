from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user

from .extensions import db
from .models import User
from .services import notify

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(request.form.get("password", "")):
            flash("Incorrect email or password.", "danger")
        elif user.account_status != "active":
            flash("This account is not active. Contact the examination office.", "warning")
        else:
            login_user(user, remember=bool(request.form.get("remember")))
            return redirect(request.args.get("next") or url_for("main.index"))
    return render_template("auth/login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        fields = {key: request.form.get(key, "").strip() for key in ("full_name", "email", "contact_number", "department", "role")}
        password = request.form.get("password", "")
        if not all(fields.values()) or not password:
            flash("Complete every required field.", "danger")
        elif fields["role"] not in {"student", "examiner"}:
            flash("You may only register as a student or examiner.", "danger")
        elif len(password) < 8:
            flash("Choose a password with at least 8 characters.", "danger")
        elif password != request.form.get("confirm_password", ""):
            flash("Passwords do not match.", "danger")
        elif User.query.filter_by(email=fields["email"].lower()).first():
            flash("An account with this email already exists.", "danger")
        else:
            status = "pending" if fields["role"] == "examiner" else "active"
            user = User(full_name=fields["full_name"], email=fields["email"].lower(), contact_number=fields["contact_number"], department=fields["department"], role=fields["role"], account_status=status)
            user.set_password(password)
            db.session.add(user)
            if status == "pending":
                flash("Your examiner registration is awaiting administrator approval.", "info")
            else:
                flash("Registration completed. You can now sign in.", "success")
            db.session.commit()
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html")


@auth_bp.post("/logout")
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile():
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        contact = request.form.get("contact_number", "").strip()
        department = request.form.get("department", "").strip()
        if not all((name, contact, department)):
            flash("Name, contact number, and department are required.", "danger")
        else:
            current_user.full_name, current_user.contact_number, current_user.department = name, contact, department
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("profile.html")


@auth_bp.route("/change-password", methods=["GET", "POST"])
def change_password():
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        if not current_user.check_password(current):
            flash("Current password is incorrect.", "danger")
        elif len(new) < 8:
            flash("Choose a password with at least 8 characters.", "danger")
        elif new != request.form.get("confirm_password", ""):
            flash("Passwords do not match.", "danger")
        else:
            current_user.set_password(new)
            notify(current_user.id, "Password changed", "Your ExamDesk password was changed successfully.", "success")
            db.session.commit()
            flash("Password changed.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/change_password.html")
