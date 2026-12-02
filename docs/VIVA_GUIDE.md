# ExamDesk viva guide

## Architecture in one minute

The application uses Flask Blueprints to separate authentication, administration, examiner, and student responsibilities. SQLite is accessed solely through SQLAlchemy ORM models. Jinja renders Bootstrap pages on the server, so primary portal actions do not rely on JavaScript.

## Why the database is normalized

- `Course` is separate from `Examination` because a course can have many assessments.
- `ExaminationRubric` gives each examination many measurable criteria.
- `ExaminationSlot` holds appointments independently of `Booking`, so availability can be calculated from active bookings.
- `Booking` connects one student to one slot while keeping cancellation history instead of deleting records.
- `Evaluation` and `EvaluationDetail` separate overall feedback from criterion-level marks.
- The examiner assignment join table models the many-to-many relationship between approved examiners and examinations.

## Key safeguards to explain

- Passwords use Werkzeug’s hash functions; the database never stores plaintext passwords.
- Flask-Login creates authenticated sessions; `roles_required` checks both the role and active account status on every protected route.
- Flask-WTF CSRF tokens protect POST forms.
- Examiners must be approved by an administrator and can only create slots for assigned examinations.
- A slot cannot overlap another active slot belonging to the same examiner.
- Booking checks status, booking window, capacity, and an existing active booking for that examination. A database unique constraint also blocks duplicate bookings of one slot.
- Evaluation checks that the examiner owns the slot, every rubric item has a value in range, totals stay within the maximum, and the booking has no existing evaluation.
- Students can only retrieve their own published results and scorecards; all other attempts receive HTTP 403.

## Good viva questions to practise

1. Why use a relationship table for examiner assignments? Because one examiner can work on several examinations and an examination can need several examiners.
2. Why preserve cancelled bookings? They provide an auditable history while their capacity is excluded from active seat counts.
3. How are results hidden? Evaluations begin as `submitted`; only an Administrator changes them to `published`.
4. What would you add for production? Alembic migrations, a transactional or partial-unique booking constraint for stronger multi-process concurrency, email delivery queueing, audit logs, rate limiting, secure production cookies, and deployment configuration.
5. Why SQLite? It is an explicit project requirement and is appropriate for this single-file academic deployment.

## AI assistance disclosure

AI was used as a coding assistant to generate and revise this implementation under the project brief. The student should independently test, understand, explain, and responsibly disclose this assistance according to IIT Madras and course rules.
