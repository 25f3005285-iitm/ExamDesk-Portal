# ExamDesk — Examination Management Portal

ExamDesk is a server-rendered Flask application for administering examinations, appointment slots, booking, rubric-based evaluation, publication of results, in-app notifications, and downloadable PDF scorecards.

It is built for the IIT Madras BS Degree MAD-1 project brief using Python, Flask, Flask-SQLAlchemy, Flask-Login, Jinja2, Bootstrap 5, and SQLite only.

## Included functionality

- Separate Admin, Examiner, and Student roles with Flask-Login and backend route protection.
- Secure command-line initialization for the first Admin; public registration only permits Student and pending Examiner accounts.
- Course, examination, examiner assignment, and rubric management.
- Slot creation rules, capacity tracking, duplicate-booking prevention, booking cancellation/history, and administrative oversight.
- Rubric-based examiner evaluation, administrator result publication, private student results, in-app notifications, and PDF scorecards.
- Server-side validation, password hashing, CSRF protection, SQLite foreign keys/constraints, and automated tests.

## Windows 11 quick start

Run these commands from the project folder in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set a long, random SECRET_KEY before any real deployment.
flask --app run init-admin
flask --app run --debug
```

Visit `http://127.0.0.1:5000`. The SQLite database is created automatically at `instance/examdesk.db` when the application starts.

## Test suite

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

The tests exercise registration, pending examiner approval state, role protection, course creation, booking capacity, cancellation/history, evaluation, publication, private result access, and PDF scorecard generation.

## Production deployment

The repository includes a Gunicorn-compatible [Procfile](Procfile), generic [wsgi.py](wsgi.py), a PythonAnywhere WSGI template, environment-driven production settings, and an idempotent `init-db` command. SQLite must live on a persistent filesystem in production; never use an ephemeral filesystem for examination records. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) before deploying.

## Typical use flow

1. Run `flask --app run init-admin` once to create the secure Administrator account.
2. Admin adds courses, creates an examination, assigns approved examiners, configures the slot and booking windows, then creates rubric criteria.
3. Approved Examiner creates non-overlapping appointment slots during the configured window.
4. Student registers, books one available slot, and may cancel inside the booking window.
5. Examiner records criterion-wise marks after the booking.
6. Admin publishes the submitted result; the Student sees it and can download a scorecard.

## Optional email

In-app notifications always work. SMTP is deliberately optional: if `SMTP_HOST` and the related settings in `.env` are absent, no email is sent and normal portal operations continue.

## Academic honesty and viva preparation

This project was built with AI assistance at the user’s request. Review and understand the code before submission or a viva, and disclose that assistance wherever your course policy requires it. The database explanation, important safeguards, and viva prompts are in [docs/VIVA_GUIDE.md](docs/VIVA_GUIDE.md). The entity-relationship diagram is in [docs/ER_DIAGRAM.md](docs/ER_DIAGRAM.md).
