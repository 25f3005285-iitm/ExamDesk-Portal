from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from flask import url_for

from app import create_app
from app.extensions import db
from app.models import Booking, Course, Evaluation, Examination, ExaminationRubric, ExaminationSlot, User
from app.services import application_today, calendar_window_is_open
from config import TestConfig


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def add_user(role, email, status="active"):
    user = User(full_name=f"{role.title()} User", email=email, role=role, contact_number="9999999999", department="Computer Science", account_status=status)
    user.set_password("Password123!")
    db.session.add(user)
    db.session.flush()
    return user


def login(client, email):
    return client.post("/login", data={"email": email, "password": "Password123!"}, follow_redirects=True)


def make_assessment():
    admin = add_user("admin", "admin@example.com")
    examiner = add_user("examiner", "examiner@example.com")
    student = add_user("student", "student@example.com")
    course = Course(course_code="BSCS2001", course_name="Database Management", description="", status="active")
    db.session.add(course); db.session.flush()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    exam = Examination(course=course, examination_name="Oral assessment", examination_type="Oral", description="", duration=30, maximum_marks=20, slot_creation_start=now - timedelta(days=2), slot_creation_end=now + timedelta(days=2), slot_booking_start=now - timedelta(days=1), slot_booking_end=now + timedelta(days=3), status="open")
    exam.assigned_examiners.append(examiner)
    db.session.add(exam); db.session.flush()
    rubric = ExaminationRubric(examination=exam, criterion_name="Conceptual understanding", description="", maximum_marks=20, weightage=100)
    slot = ExaminationSlot(examination=exam, examiner=examiner, exam_date=date.today() + timedelta(days=1), start_time=time(10), end_time=time(10, 30), maximum_capacity=1)
    db.session.add_all([rubric, slot]); db.session.commit()
    return admin, examiner, student, course, exam, slot


def make_searchable_examinations():
    student = add_user("student", "searcher@example.com")
    cs_course = Course(course_code="CS22351", course_name="Algorithms", description="", status="active")
    math_course = Course(course_code="MA1001", course_name="Calculus", description="", status="active")
    db.session.add_all([cs_course, math_course]); db.session.flush()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    common = {
        "description": "", "duration": 30, "maximum_marks": 20,
        "slot_creation_start": now - timedelta(days=2), "slot_creation_end": now + timedelta(days=2),
        "slot_booking_start": now - timedelta(days=1), "slot_booking_end": now + timedelta(days=3),
    }
    exams = [
        Examination(course=cs_course, examination_name="Written Algorithms", examination_type="Written", status="open", **common),
        Examination(course=cs_course, examination_name="Oral Algorithms", examination_type="Oral", status="open", **common),
        Examination(course=cs_course, examination_name="Written Archive", examination_type="Written", status="closed", **common),
        Examination(course=math_course, examination_name="Written Calculus", examination_type="Written", status="open", **common),
    ]
    db.session.add_all(exams); db.session.commit()
    return student.email


def test_student_registration_and_pending_examiner(client, app):
    response = client.post("/register", data={"full_name": "Learner", "email": "learner@example.com", "contact_number": "9999999999", "department": "Data Science", "role": "student", "password": "Password123!", "confirm_password": "Password123!"}, follow_redirects=True)
    assert b"Registration completed" in response.data
    response = client.post("/register", data={"full_name": "Teacher", "email": "teacher@example.com", "contact_number": "9999999999", "department": "Data Science", "role": "examiner", "password": "Password123!", "confirm_password": "Password123!"}, follow_redirects=True)
    assert b"awaiting" in response.data
    with app.app_context():
        assert User.query.filter_by(email="teacher@example.com").one().account_status == "pending"


def test_all_templates_compile(app):
    with app.app_context():
        for template_name in app.jinja_env.list_templates():
            app.jinja_env.get_template(template_name)


def test_static_and_template_paths_are_available(app):
    assert (Path(app.static_folder) / "css" / "app.css").is_file()
    assert (Path(app.root_path) / app.template_folder / "student" / "examinations.html").is_file()
    with app.test_request_context():
        assert url_for("static", filename="css/app.css") == "/static/css/app.css"


def test_external_sqlite_parent_directory_is_initialized_safely(tmp_path):
    database_path = tmp_path / "persistent-data" / "examdesk.db"

    class PersistentSqliteConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{database_path.as_posix()}"

    persistent_app = create_app(PersistentSqliteConfig)
    with persistent_app.app_context():
        assert database_path.exists()
        db.drop_all()
        db.session.remove()


def test_init_admin_refuses_duplicate_administrator(app):
    with app.app_context():
        add_user("admin", "existing-admin@example.com")
        db.session.commit()

    result = app.test_cli_runner().invoke(
        args=["init-admin"],
        input="Ignored User\nignored@example.com\nPassword123!\nPassword123!\n",
    )

    assert result.exit_code != 0
    assert "will not create a duplicate administrator" in result.output
    with app.app_context():
        assert User.query.filter_by(role="admin").count() == 1


def test_roles_course_and_access_controls(client, app):
    with app.app_context():
        admin = add_user("admin", "admin@example.com")
        student = add_user("student", "student@example.com")
        db.session.commit()
        admin_email, student_email = admin.email, student.email
    login(client, admin_email)
    assert client.get("/admin/").status_code == 200
    response = client.post("/admin/courses", data={"course_code": "BSCS1001", "course_name": "Python", "description": ""}, follow_redirects=True)
    assert b"Course created" in response.data
    client.post("/logout")
    login(client, student_email)
    assert client.get("/admin/courses").status_code == 403


def test_booking_capacity_cancellation_and_history(client, app):
    with app.app_context():
        _, _, student, _, exam, slot = make_assessment()
        slot_id, exam_id, student_email = slot.id, exam.id, student.email
    login(client, student_email)
    response = client.post(f"/student/slots/{slot_id}/book", follow_redirects=True)
    assert b"Slot booked successfully" in response.data
    response = client.post(f"/student/slots/{slot_id}/book", follow_redirects=True)
    assert b"full" in response.data.lower() or b"already have" in response.data.lower()
    with app.app_context():
        booking = Booking.query.one()
        booking_id = booking.id
        assert booking.status == "booked" and booking.slot.status == "full"
    response = client.post(f"/student/bookings/{booking_id}/cancel", follow_redirects=True)
    assert b"capacity restored" in response.data
    with app.app_context():
        booking = Booking.query.one()
        assert booking.status == "cancelled" and booking.slot.status == "open"


def test_examiner_evaluation_publish_and_private_result(client, app):
    with app.app_context():
        admin, examiner, student, _, _, slot = make_assessment()
        booking = Booking(student=student, slot=slot)
        db.session.add(booking); db.session.commit()
        rubric_id = ExaminationRubric.query.filter_by(examination_id=slot.examination_id).one().id
        admin_email, examiner_email, student_email, booking_id = admin.email, examiner.email, student.email, booking.id
    login(client, examiner_email)
    response = client.post(f"/examiner/bookings/{booking_id}/evaluate", data={f"marks_{rubric_id}": "18", f"remarks_{rubric_id}": "Good", "remarks": "Strong work"}, follow_redirects=True)
    assert b"Evaluation submitted" in response.data
    with app.app_context():
        evaluation = Evaluation.query.one()
        evaluation_id = evaluation.id
        assert float(evaluation.total_marks) == 18
    client.post("/logout")
    login(client, admin_email)
    response = client.post(f"/admin/evaluations/{evaluation_id}/publish", follow_redirects=True)
    assert b"Result published" in response.data
    client.post("/logout")
    login(client, student_email)
    assert client.get(f"/student/results/{evaluation_id}").status_code == 200
    assert client.get(f"/student/results/{evaluation_id}/scorecard").mimetype == "application/pdf"
    with app.app_context():
        other = add_user("student", "other@example.com")
        db.session.commit()
    client.post("/logout")
    login(client, "other@example.com")
    assert client.get(f"/student/results/{evaluation_id}").status_code == 403


def test_examination_listing_loads_without_filters(client, app):
    with app.app_context():
        student_email = make_searchable_examinations()
    login(client, student_email)
    response = client.get("/student/examinations")
    assert response.status_code == 200
    assert b"Written Algorithms" in response.data
    assert b"Oral Algorithms" in response.data
    assert b"Written Archive" not in response.data


def test_examination_listing_searches_by_course_code(client, app):
    with app.app_context():
        student_email = make_searchable_examinations()
    login(client, student_email)
    response = client.get("/student/examinations?q=CS22351&status=open")
    assert response.status_code == 200
    assert b"Written Algorithms" in response.data
    assert b"Oral Algorithms" in response.data
    assert b"Written Calculus" not in response.data


def test_examination_listing_filters_by_type(client, app):
    with app.app_context():
        student_email = make_searchable_examinations()
    login(client, student_email)
    response = client.get("/student/examinations?type=Written&status=")
    assert response.status_code == 200
    assert b"Written Algorithms" in response.data
    assert b"Written Archive" in response.data
    assert b"Written Calculus" in response.data
    assert b"Oral Algorithms" not in response.data


def test_examination_listing_filters_by_status(client, app):
    with app.app_context():
        student_email = make_searchable_examinations()
    login(client, student_email)
    response = client.get("/student/examinations?status=closed")
    assert response.status_code == 200
    assert b"Written Archive" in response.data
    assert b"Written Algorithms" not in response.data


def test_examination_listing_combines_all_filters(client, app):
    with app.app_context():
        student_email = make_searchable_examinations()
    login(client, student_email)
    response = client.get("/student/examinations?q=CS22351&type=Written&status=open")
    assert response.status_code == 200
    assert b"Written Algorithms" in response.data
    assert b"Written Archive" not in response.data
    assert b"Written Calculus" not in response.data


@pytest.mark.parametrize(
    ("check_date", "expected"),
    [
        (date(2026, 12, 1), False),  # one day before
        (date(2026, 12, 2), True),   # first day
        (date(2026, 12, 3), True),   # inside the period
        (date(2026, 12, 4), True),   # final day
        (date(2026, 12, 5), False),  # one day after
    ],
)
def test_slot_creation_period_is_date_inclusive(check_date, expected):
    start = datetime(2026, 12, 2, 15, 15)
    end = datetime(2026, 12, 4, 15, 15)
    assert calendar_window_is_open(start, end, check_date) is expected


def test_cs22302_stored_slot_creation_dates_are_inclusive():
    """Regression for the actual FAT-1 / CS22302 values inspected in SQLite."""
    stored_start = datetime(2026, 12, 2, 15, 15)
    stored_end = datetime(2026, 12, 4, 15, 15)
    assert calendar_window_is_open(stored_start, stored_end, date(2026, 12, 2))
    assert calendar_window_is_open(stored_start, stored_end, date(2026, 12, 4))


def test_examiner_creates_slot_for_selected_assigned_examination(client, app):
    with app.app_context():
        _, examiner, _, course, _, _ = make_assessment()
        today = application_today()
        second_exam = Examination(
            course=course,
            examination_name="Selected assessment",
            examination_type="Written",
            description="",
            duration=45,
            maximum_marks=30,
            slot_creation_start=datetime.combine(today, time(15, 15)),
            slot_creation_end=datetime.combine(today + timedelta(days=2), time(15, 15)),
            slot_booking_start=datetime.combine(today + timedelta(days=3), time(10)),
            slot_booking_end=datetime.combine(today + timedelta(days=5), time(10)),
            status="open",
        )
        second_exam.assigned_examiners.append(examiner)
        db.session.add(second_exam)
        db.session.commit()
        examiner_email, selected_exam_id = examiner.email, second_exam.id

    login(client, examiner_email)
    response = client.post(
        "/examiner/slots",
        data={
            "examination_id": str(selected_exam_id),
            "exam_date": (today + timedelta(days=1)).isoformat(),
            "start_time": "12:00",
            "end_time": "12:45",
            "maximum_capacity": "2",
        },
        follow_redirects=True,
    )
    assert b"Slot created" in response.data
    with app.app_context():
        created_slot = ExaminationSlot.query.filter_by(examination_id=selected_exam_id).one()
        assert created_slot.maximum_capacity == 2
