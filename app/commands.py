import click
from flask.cli import with_appcontext

from .extensions import db
from .models import User


def register_commands(app):
    @app.cli.command("init-db")
    @with_appcontext
    def init_db():
        """Create missing database tables without deleting existing records."""
        db.create_all()
        click.echo("Database tables are ready; existing records were preserved.")

    @app.cli.command("init-admin")
    @click.option("--name", prompt="Full name")
    @click.option("--email", prompt="Email")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option("--department", default="Examination Cell", show_default=True)
    @with_appcontext
    def init_admin(name, email, password, department):
        """Create the first admin account securely from the command line."""
        if User.query.filter_by(role="admin").first():
            raise click.ClickException(
                "An administrator account already exists. Use that account or reset its password; "
                "init-admin will not create a duplicate administrator."
            )
        if User.query.filter_by(email=email.strip().lower()).first():
            raise click.ClickException("An account with that email already exists.")
        user = User(full_name=name.strip(), email=email.strip().lower(), role="admin", contact_number="Not set", department=department, account_status="active")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Admin account created for {user.email}.")
