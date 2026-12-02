from pathlib import Path
import os

from flask import Flask, render_template
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

from config import Config, DEVELOPMENT_SECRET_KEY
from .extensions import csrf, db, login_manager


def create_app(config_object=Config):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)
    _apply_environment_overrides(app)
    if app.config["APP_ENV"] == "production" and app.config["SECRET_KEY"] == DEVELOPMENT_SECRET_KEY:
        raise RuntimeError("SECRET_KEY must be set to a unique value when APP_ENV=production.")
    _ensure_sqlite_parent_directory(app.config["SQLALCHEMY_DATABASE_URI"])

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .auth import auth_bp
    from .admin import admin_bp
    from .examiner import examiner_bp
    from .student import student_bp
    from .main import main_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(examiner_bp, url_prefix="/examiner")
    app.register_blueprint(student_bp, url_prefix="/student")

    from .commands import register_commands
    register_commands(app)

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    with app.app_context():
        from . import models  # noqa: F401
        db.create_all()
    return app


def _apply_environment_overrides(app):
    """Apply environment variables after dotenv is loaded, without affecting tests."""
    values = {
        "APP_ENV": os.getenv("APP_ENV"),
        "SECRET_KEY": os.getenv("SECRET_KEY"),
        "SQLALCHEMY_DATABASE_URI": os.getenv("DATABASE_URL"),
        "APPLICATION_TIMEZONE": os.getenv("APPLICATION_TIMEZONE"),
    }
    for key, value in values.items():
        if value:
            if key == "SQLALCHEMY_DATABASE_URI":
                value = _normalize_database_url(value)
            app.config[key] = value


def _ensure_sqlite_parent_directory(database_uri):
    """Create a configured SQLite parent directory without touching its database file."""
    url = make_url(database_uri)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return
    Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)


def _normalize_database_url(database_uri):
    """Use psycopg 3 explicitly for PostgreSQL URLs, including Neon URLs."""
    if database_uri.startswith("postgres://"):
        return database_uri.replace("postgres://", "postgresql+psycopg://", 1)
    if database_uri.startswith("postgresql://"):
        return database_uri.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_uri
