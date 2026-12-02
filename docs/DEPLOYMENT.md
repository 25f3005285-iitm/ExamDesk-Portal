# Production deployment

This repository is prepared for deployment but is **not deployed automatically**. Keep the GitHub repository private and never commit `.env`, the SQLite database, SMTP credentials, or administrator passwords.

## PythonAnywhere manual Flask deployment

These instructions use the repository at `https://github.com/AkshiRama/ExamDesk-Portal` and a project directory named `ExamDesk-Portal`. Replace `YOUR_PYTHONANYWHERE_USERNAME` wherever it appears. PythonAnywhere's Web tab uses its own WSGI file; do not attempt to run `flask run`, Gunicorn, or the Flask development server as the website process.

### 1. Clone and install from a Bash console

In a PythonAnywhere Bash console, choose a Python version that is both available on your account and selected later for the Web app. Use exactly the same version for the virtual environment and Web-tab app.

```bash
cd ~
git clone https://github.com/AkshiRama/ExamDesk-Portal.git
cd ~/ExamDesk-Portal
python3.12 -m venv ~/.virtualenvs/examdesk-portal-venv
source ~/.virtualenvs/examdesk-portal-venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
mkdir -p ~/ExamDesk-Portal/instance
chmod 700 ~/ExamDesk-Portal/instance
```

If Python 3.12 is not offered by your PythonAnywhere account, substitute an available supported version consistently in both places. The listed dependencies are compatible with PythonAnywhere's Linux virtualenv workflow; the conditional Gunicorn dependency is harmless but is not used by the standard manual-Web-tab WSGI setup.

### 2. Create the production environment file

Create `~/ExamDesk-Portal/.env` on PythonAnywhere; it is ignored by Git. Generate a secret in the Bash console, then paste it into the file with a private editor such as `nano`:

```bash
source ~/.virtualenvs/examdesk-portal-venv/bin/activate
python -c "import secrets; print(secrets.token_urlsafe(48))"
nano ~/ExamDesk-Portal/.env
chmod 600 ~/ExamDesk-Portal/.env
```

The file must contain your own generated secret, not the example below:

```text
APP_ENV=production
SECRET_KEY=PASTE_A_LONG_RANDOM_VALUE_HERE
DATABASE_URL=sqlite:////home/YOUR_PYTHONANYWHERE_USERNAME/ExamDesk-Portal/instance/examdesk.db
APPLICATION_TIMEZONE=Asia/Kolkata
```

The database path is a persistent file in your PythonAnywhere home directory, never `/tmp`. Do not copy the local database unless you deliberately want its local data in production. If you do need to migrate it later, stop the web app first, transfer the file privately, set restrictive permissions, and back it up before replacing any production database.

### 3. Initialize safely

```bash
cd ~/ExamDesk-Portal
source ~/.virtualenvs/examdesk-portal-venv/bin/activate
flask --app run init-db
flask --app run init-admin
```

`init-db` is idempotent: it calls `create_all()` and never deletes rows. Run `init-admin` only when no administrator exists. It now refuses to create another administrator if one already exists, and its password prompt is hidden.

### 4. Configure the PythonAnywhere Web app

1. Open the **Web** tab, choose **Add a new web app**, then choose **Manual Configuration**.
2. Select the same Python version used in the virtual environment.
3. Set **Source code** and **Working directory** to `/home/YOUR_PYTHONANYWHERE_USERNAME/ExamDesk-Portal`.
4. Set **Virtualenv** to `/home/YOUR_PYTHONANYWHERE_USERNAME/.virtualenvs/examdesk-portal-venv`.
5. Open the WSGI configuration file linked on the Web tab (normally under `/var/www/`). Replace its contents with the contents of `deployment/pythonanywhere_wsgi.py.example`, changing only `YOUR_PYTHONANYWHERE_USERNAME`.
6. Under **Static files**, add this mapping:

   | URL | Directory |
   | --- | --- |
   | `/static/` | `/home/YOUR_PYTHONANYWHERE_USERNAME/ExamDesk-Portal/app/static` |

7. Click **Reload** on the Web tab.

Flask templates remain in `app/templates` and are loaded by the installed `app` package. The static mapping serves the existing `url_for('static', ...)` paths; test it after reload at `/static/css/app.css`.

### 5. Verify and troubleshoot

After a reload, visit the site and sign in. If it fails, check the Error log link on the Web tab; do not paste `.env` values into support forums or a GitHub issue. Common checks are: the WSGI project path, the selected virtualenv, the Python version, the static mapping, and the absolute SQLite URL.

For updates, pull the reviewed commit in a Bash console, reactivate the virtualenv, reinstall requirements if they changed, run `flask --app run init-db`, and click **Reload**. Do not run `init-admin` on an existing deployment.

## Generic Linux WSGI hosts

For non-PythonAnywhere Linux hosts, the included [Procfile](../Procfile) uses one Gunicorn worker because SQLite permits limited concurrent writes. Use a persistent volume, set `APP_ENV=production` and a unique `SECRET_KEY`, then run `flask --app run init-db` before starting the WSGI service.


## Vercel + Neon PostgreSQL

This project can run as a Flask application on Vercel's Python runtime. Set `APP_ENV=production`, a unique `SECRET_KEY`, and `DATABASE_URL` in Vercel Project Settings. For Neon, use the pooled connection string and keep it secret. The application normalizes standard PostgreSQL URLs to the psycopg 3 driver.

Before the first deployment, migrate the local SQLite data into a new, empty Neon database from your local machine:

1. Install the updated requirements: `python -m pip install -r requirements.txt`.
2. Set `DATABASE_URL` to the Neon pooled connection string in your local terminal session (do not commit it or paste it into chat).
3. Run `python scripts/migrate_sqlite_to_neon.py`.
4. Confirm the script reports matching source and target row counts.
5. Add the same `DATABASE_URL` and a unique `SECRET_KEY` as Vercel environment variables.

The migration script refuses to copy into a non-empty target and never modifies `instance/examdesk.db`. Keep `instance/` out of the deployment bundle.
