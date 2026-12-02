from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from .decorators import roles_required
from .extensions import db
from .models import Booking, Course, Evaluation, Examination, ExaminationRubric, ExaminationSlot, User
from .services import notify, update_slot_status

admin_bp = Blueprint("admin", __name__)


def _value(name, required=True):
    value = request.form.get(name, "").strip()
    if required and not value:
        raise ValueError(f"{name.replace('_', ' ').title()} is required.")
    return value


def _datetime(name):
    try:
        return datetime.fromisoformat(_value(name))
    except ValueError:
        raise ValueError(f"Enter a valid {name.replace('_', ' ')}.")


def _decimal(name):
    try:
        value = Decimal(_value(name))
    except InvalidOperation:
        raise ValueError(f"Enter a valid {name.replace('_', ' ')}.")
    if value < 0:
        raise ValueError(f"{name.replace('_', ' ').title()} cannot be negative.")
    return value


@admin_bp.get("/")
@roles_required("admin")
def dashboard():
    stats = {
        "students": User.query.filter_by(role="student").count(),
        "examiners": User.query.filter_by(role="examiner", account_status="active").count(),
        "pending_examiners": User.query.filter_by(role="examiner", account_status="pending").count(),
        "courses": Course.query.count(), "examinations": Examination.query.count(), "slots": ExaminationSlot.query.count(),
        "bookings": Booking.query.filter_by(status="booked").count(),
        "pending_evaluations": Booking.query.filter_by(status="booked").outerjoin(Evaluation).filter(Evaluation.id.is_(None)).count(),
        "completed": Evaluation.query.filter_by(evaluation_status="published").count(),
    }
    latest_bookings = Booking.query.order_by(Booking.booking_date.desc()).limit(6).all()
    all_slots = ExaminationSlot.query.filter(ExaminationSlot.status != "cancelled").all()
    total_capacity = sum(slot.maximum_capacity for slot in all_slots)
    occupied = sum(slot.active_booking_count for slot in all_slots)
    submitted = Evaluation.query.count()
    published = Evaluation.query.filter_by(evaluation_status="published").count()
    week_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)
    booking_trend = Booking.query.filter(Booking.booking_date >= week_ago, Booking.status == "booked").count()
    examiner_workload = []
    for examiner in User.query.filter_by(role="examiner", account_status="active").order_by(User.full_name).all():
        assigned_slots = ExaminationSlot.query.filter_by(examiner_id=examiner.id).count()
        active_bookings = Booking.query.join(Booking.slot).filter(ExaminationSlot.examiner_id == examiner.id, Booking.status == "booked").count()
        examiner_workload.append((examiner, assigned_slots, active_bookings))
    operations = {
        "slot_utilization": round((occupied / total_capacity * 100) if total_capacity else 0),
        "evaluation_completion": round((published / submitted * 100) if submitted else 0),
        "weekly_bookings": booking_trend,
        "workload": examiner_workload,
    }
    return render_template("admin/dashboard.html", stats=stats, latest_bookings=latest_bookings, operations=operations)


@admin_bp.route("/courses", methods=["GET", "POST"])
@roles_required("admin")
def courses():
    if request.method == "POST":
        try:
            code = _value("course_code").upper()
            if Course.query.filter_by(course_code=code).first():
                raise ValueError("That course code already exists.")
            db.session.add(Course(course_code=code, course_name=_value("course_name"), description=_value("description", False)))
            db.session.commit()
            flash("Course created.", "success")
        except ValueError as error:
            flash(str(error), "danger")
        return redirect(url_for("admin.courses"))
    query = request.args.get("q", "").strip()
    courses = Course.query
    if query:
        courses = courses.filter(db.or_(Course.course_code.ilike(f"%{query}%"), Course.course_name.ilike(f"%{query}%")))
    return render_template("admin/courses.html", courses=courses.order_by(Course.course_code).all(), query=query)


@admin_bp.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@roles_required("admin")
def edit_course(course_id):
    course = db.get_or_404(Course, course_id)
    if request.method == "POST":
        try:
            code = _value("course_code").upper()
            duplicate = Course.query.filter(Course.course_code == code, Course.id != course.id).first()
            if duplicate:
                raise ValueError("That course code already exists.")
            course.course_code, course.course_name, course.description = code, _value("course_name"), _value("description", False)
            db.session.commit(); flash("Course updated.", "success")
            return redirect(url_for("admin.courses"))
        except ValueError as error:
            flash(str(error), "danger")
    return render_template("admin/course_form.html", course=course)


@admin_bp.post("/courses/<int:course_id>/toggle")
@roles_required("admin")
def toggle_course(course_id):
    course = db.get_or_404(Course, course_id)
    course.status = "inactive" if course.status == "active" else "active"
    db.session.commit(); flash("Course status updated.", "success")
    return redirect(url_for("admin.courses"))


@admin_bp.post("/courses/<int:course_id>/delete")
@roles_required("admin")
def delete_course(course_id):
    course = db.get_or_404(Course, course_id)
    if course.examinations:
        flash("A course with examinations cannot be deleted. Deactivate it instead.", "warning")
    else:
        db.session.delete(course); db.session.commit(); flash("Course deleted.", "success")
    return redirect(url_for("admin.courses"))


def _save_examination(exam=None):
    course = db.session.get(Course, int(_value("course_id")))
    if not course or course.status != "active":
        raise ValueError("Choose an active course.")
    creation_start, creation_end = _datetime("slot_creation_start"), _datetime("slot_creation_end")
    booking_start, booking_end = _datetime("slot_booking_start"), _datetime("slot_booking_end")
    if creation_end.date() < creation_start.date() or booking_end.date() < booking_start.date():
        raise ValueError("Each closing date must be on or after its opening date.")
    if booking_start.date() < creation_start.date():
        raise ValueError("Slot booking cannot begin before slot creation.")
    exam = exam or Examination()
    exam.course = course
    exam.examination_name = _value("examination_name")
    exam.examination_type = _value("examination_type")
    exam.description = _value("description", False)
    try:
        exam.duration = int(_value("duration"))
    except ValueError:
        raise ValueError("Duration must be a whole number of minutes.")
    if exam.duration <= 0:
        raise ValueError("Duration must be greater than zero.")
    exam.maximum_marks = _decimal("maximum_marks")
    if exam.maximum_marks <= 0:
        raise ValueError("Maximum marks must be greater than zero.")
    exam.slot_creation_start, exam.slot_creation_end = creation_start, creation_end
    exam.slot_booking_start, exam.slot_booking_end = booking_start, booking_end
    exam.status = request.form.get("status", "draft") if request.form.get("status") in {"draft", "open", "closed"} else "draft"
    examiner_ids = [int(i) for i in request.form.getlist("examiner_ids") if i.isdigit()]
    exam.assigned_examiners = User.query.filter(User.id.in_(examiner_ids), User.role == "examiner", User.account_status == "active").all() if examiner_ids else []
    return exam


@admin_bp.route("/examinations", methods=["GET", "POST"])
@roles_required("admin")
def examinations():
    if request.method == "POST":
        try:
            exam = _save_examination()
            db.session.add(exam); db.session.commit(); flash("Examination created.", "success")
        except (ValueError, TypeError) as error:
            db.session.rollback(); flash(str(error), "danger")
        return redirect(url_for("admin.examinations"))
    return render_template("admin/examinations.html", examinations=Examination.query.order_by(Examination.created_at.desc()).all(), courses=Course.query.filter_by(status="active").order_by(Course.course_code).all(), examiners=User.query.filter_by(role="examiner", account_status="active").order_by(User.full_name).all())


@admin_bp.route("/examinations/<int:exam_id>/edit", methods=["GET", "POST"])
@roles_required("admin")
def edit_examination(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    if request.method == "POST":
        try:
            _save_examination(exam); db.session.commit(); flash("Examination updated.", "success")
            return redirect(url_for("admin.examinations"))
        except (ValueError, TypeError) as error:
            db.session.rollback(); flash(str(error), "danger")
    return render_template("admin/examination_form.html", exam=exam, courses=Course.query.filter_by(status="active").all(), examiners=User.query.filter_by(role="examiner", account_status="active").order_by(User.full_name).all())


@admin_bp.post("/examinations/<int:exam_id>/delete")
@roles_required("admin")
def delete_examination(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    if any(slot.bookings for slot in exam.slots):
        flash("An examination with booking history cannot be deleted. Close it instead.", "warning")
    else:
        db.session.delete(exam); db.session.commit(); flash("Examination deleted.", "success")
    return redirect(url_for("admin.examinations"))


@admin_bp.post("/examinations/<int:exam_id>/status")
@roles_required("admin")
def update_examination_status(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    status = request.form.get("status")
    if status not in {"draft", "open", "closed"}:
        abort(400)
    exam.status = status; db.session.commit(); flash("Examination status updated.", "success")
    return redirect(url_for("admin.examinations"))


@admin_bp.route("/examinations/<int:exam_id>/rubrics", methods=["GET", "POST"])
@roles_required("admin")
def rubrics(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    if request.method == "POST":
        try:
            maximum = _decimal("maximum_marks")
            if maximum <= 0 or exam.rubric_maximum + float(maximum) > float(exam.maximum_marks):
                raise ValueError("Rubric marks cannot exceed the examination maximum.")
            weightage = _decimal("weightage")
            db.session.add(ExaminationRubric(examination=exam, criterion_name=_value("criterion_name"), description=_value("description", False), maximum_marks=maximum, weightage=weightage))
            db.session.commit(); flash("Rubric criterion added.", "success")
        except ValueError as error:
            flash(str(error), "danger")
        return redirect(url_for("admin.rubrics", exam_id=exam.id))
    return render_template("admin/rubrics.html", exam=exam)


@admin_bp.post("/rubrics/<int:rubric_id>/delete")
@roles_required("admin")
def delete_rubric(rubric_id):
    rubric = db.get_or_404(ExaminationRubric, rubric_id)
    exam_id = rubric.examination_id
    if rubric.evaluation_details:
        flash("A used rubric criterion cannot be deleted.", "warning")
    else:
        db.session.delete(rubric); db.session.commit(); flash("Rubric criterion deleted.", "success")
    return redirect(url_for("admin.rubrics", exam_id=exam_id))


@admin_bp.route("/rubrics/<int:rubric_id>/edit", methods=["GET", "POST"])
@roles_required("admin")
def edit_rubric(rubric_id):
    rubric = db.get_or_404(ExaminationRubric, rubric_id)
    exam = rubric.examination
    if request.method == "POST":
        try:
            maximum = _decimal("maximum_marks")
            remaining = exam.rubric_maximum - float(rubric.maximum_marks)
            if maximum <= 0 or remaining + float(maximum) > float(exam.maximum_marks):
                raise ValueError("Rubric marks cannot exceed the examination maximum.")
            rubric.criterion_name = _value("criterion_name")
            rubric.description = _value("description", False)
            rubric.maximum_marks = maximum
            rubric.weightage = _decimal("weightage")
            db.session.commit(); flash("Rubric criterion updated.", "success")
            return redirect(url_for("admin.rubrics", exam_id=exam.id))
        except ValueError as error:
            flash(str(error), "danger")
    return render_template("admin/rubric_form.html", rubric=rubric, exam=exam)


@admin_bp.get("/examiners")
@roles_required("admin")
def examiners():
    return render_template("admin/users.html", users=User.query.filter_by(role="examiner").order_by(User.created_at.desc()).all(), title="Examiner management", kind="examiner")


@admin_bp.post("/examiners/<int:user_id>/status")
@roles_required("admin")
def examiner_status(user_id):
    user = db.get_or_404(User, user_id)
    if user.role != "examiner": abort(404)
    status = request.form.get("status")
    if status not in {"active", "rejected", "inactive"}: abort(400)
    user.account_status = status
    if status == "active": notify(user.id, "Examiner account approved", "Your ExamDesk examiner account is active.", "success")
    db.session.commit(); flash("Examiner account status updated.", "success")
    return redirect(url_for("admin.examiners"))


@admin_bp.get("/students")
@roles_required("admin")
def students():
    query = request.args.get("q", "").strip()
    users = User.query.filter_by(role="student")
    if query:
        users = users.filter(db.or_(User.full_name.ilike(f"%{query}%"), User.email.ilike(f"%{query}%")))
    return render_template("admin/users.html", users=users.order_by(User.full_name).all(), title="Student records", kind="student", query=query)


@admin_bp.get("/students/<int:user_id>")
@roles_required("admin")
def student_profile(user_id):
    student = db.get_or_404(User, user_id)
    if student.role != "student": abort(404)
    return render_template("admin/student_profile.html", student=student, bookings=Booking.query.filter_by(student_id=student.id).order_by(Booking.booking_date.desc()).all())


@admin_bp.route("/bookings", methods=["GET", "POST"])
@roles_required("admin")
def bookings():
    if request.method == "POST":
        booking = db.get_or_404(Booking, int(request.form.get("booking_id", 0)))
        new_slot = db.get_or_404(ExaminationSlot, int(request.form.get("slot_id", 0)))
        if (booking.status != "booked" or new_slot.examination_id != booking.slot.examination_id
                or new_slot.status != "open" or new_slot.available_seats <= 0):
            flash("Choose a non-full slot for the same examination.", "danger")
        else:
            old_slot = booking.slot
            booking.slot = new_slot
            update_slot_status(old_slot); update_slot_status(new_slot)
            notify(booking.student_id, "Booking rescheduled", f"Your {new_slot.examination.examination_name} booking was rescheduled to {new_slot.exam_date:%d %b %Y}.", "info")
            db.session.commit(); flash("Booking rescheduled.", "success")
        return redirect(url_for("admin.bookings"))
    query = request.args.get("q", "").strip()
    result = Booking.query.join(Booking.student).join(Booking.slot).join(ExaminationSlot.examination)
    if query:
        result = result.filter(db.or_(User.full_name.ilike(f"%{query}%"), Examination.examination_name.ilike(f"%{query}%")))
    return render_template("admin/bookings.html", bookings=result.order_by(Booking.booking_date.desc()).all(), query=query)


@admin_bp.post("/evaluations/<int:evaluation_id>/publish")
@roles_required("admin")
def publish_evaluation(evaluation_id):
    evaluation = db.get_or_404(Evaluation, evaluation_id)
    if evaluation.evaluation_status == "published":
        flash("This result is already published.", "info")
    else:
        evaluation.evaluation_status = "published"; evaluation.published_at = datetime.now(timezone.utc).replace(tzinfo=None)
        notify(evaluation.booking.student_id, "Result published", f"Your result for {evaluation.booking.slot.examination.examination_name} is now available.", "success")
        db.session.commit(); flash("Result published to the student.", "success")
    return redirect(request.referrer or url_for("admin.dashboard"))
