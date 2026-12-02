# Production deployment

This project is prepared for deployment but is **not deployed by this repository**. Keep the repository private if it contains project-specific material, and do not store credentials in Git.

## Required production environment variables

Set these in the deployment provider's secret/environment settings, not in a committed file:

```text
APP_ENV=production
SECRET_KEY=<a long, unique random value>
DATABASE_URL=sqlite:////var/lib/examdesk/examdesk.db
APPLICATION_TIMEZONE=Asia/Kolkata
PORT=8000
```

`APP_ENV=production` disables Flask debug mode, enables secure session cookies, and refuses to start if `SECRET_KEY` has not been supplied.

SMTP remains optional. If configured, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_FROM` in the provider’s secret store. The portal still works with only in-app notifications when SMTP is absent.

## SQLite persistence requirement

SQLite is a file database. An ephemeral deployment filesystem will discard records on restart or redeploy. Mount a persistent, writable volume and point `DATABASE_URL` at a database file on that volume, such as `/var/lib/examdesk/examdesk.db` above.

Use a single Gunicorn worker with SQLite, as in the supplied `Procfile`; multiple independent worker processes can contend for SQLite writes. For a multi-worker production service, migrate to a server database only after confirming that it is permitted by your project requirements.

## Deploy on a Linux WSGI host

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
mkdir -p /var/lib/examdesk
export APP_ENV=production
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export DATABASE_URL="sqlite:////var/lib/examdesk/examdesk.db"
flask --app run init-db
flask --app run init-admin
gunicorn --workers 1 --threads 4 --bind 0.0.0.0:8000 wsgi:app
```

`init-db` is idempotent: it calls `create_all()` and does not delete existing records. Run `init-admin` only when no administrator exists; its password prompt is hidden and credentials are not written to source control.

Terminate TLS at the deployment platform or reverse proxy and serve the app over HTTPS. Do not expose the Flask development server to the internet.
