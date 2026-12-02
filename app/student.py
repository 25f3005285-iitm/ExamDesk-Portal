from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy import or_, select, text

from .decorators import roles_required
from .extensions import db
from .models import Booking, Course, Evaluation, Examination, ExaminationSlot, Notification
from .services import booking_is_valid, calendar_window_is_open, notify, scorecard_pdf, update_slot_status

student_bp = Blueprint("student", __name__)


@student_bp.get("/")
@roles_required("student")
def dashboard():
    bookings = Booking.query.filter_by(student_id=current_user.id).order_by(Booking.booking_date.desc()).all()
    open_exams = Examination.query.filter_by(status="open").count()
    results = [b.evaluation for b in bookings if b.evaluation and b.evaluation.evaluation_status == "published"]
    return render_template("student/dashboard.html", bookings=bookings[:5], open_exams=open_exams, results=results[:5])


@student_bp.get("/examinations")
@roles_required("student")
def examinations():
    query, exam_type, status = request.args.get("q", "").strip(), request.args.get("type", ""), request.args.get("status", "open")
    records = Examination.query.join(Course, Examination.course_id == Course.id)
    if query:
        records = records.filter(or_(Examination.examination_name.ilike(f"%{query}%"), Course.course_code.ilike(f"%{query}%")))
    if exam_type:
        records = records.filter(Examination.examination_type == exam_type)
    if status:
        records = records.filter(Examination.status == status)
    examinations = records.order_by(Examination.created_at.desc(), Examination.id.desc()).all()
    return render_template("student/examinations.html", examinations=examinations, query=query, selected_type=exam_type, selected_status=status)


@student_bp.get("/examinations/<int:exam_id>")
@roles_required("student")
def examination_detail(exam_id):
    exam = db.get_or_404(Examination, exam_id)
    slots = [slot for slot in exam.slots if slot.status == "open" and slot.available_seats > 0]
    existing = Booking.query.join(Booking.slot).filter(Booking.student_id == current_user.id, Booking.status == "booked", ExaminationSlot.examination_id == exam.id).first()
    return render_template("student/examination_detail.html", exam=exam, slots=slots, existing=existing, booking_open=calendar_window_is_open(exam.slot_booking_start, exam.slot_booking_end))


@student_bp.post("/slots/<int:slot_id>/book")
@roles_required("student")
def book_slot(slot_id):
    # Serialize capacity checks per slot on both supported databases.
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
        slot = db.session.get(ExaminationSlot, slot_id)
    else:
        slot = db.session.execute(
            select(ExaminationSlot)
            .where(ExaminationSlot.id == slot_id)
            .with_for_update()
        ).scalar_one_or_none()
    if not slot:
        db.session.rollback(); abort(404)
    exam_id = slot.examination_id
    valid, message = booking_is_valid(slot, current_user.id)
    if not valid:
        db.session.rollback(); flash(message, "danger")
    else:
        booking = Booking(student=current_user, slot=slot)
        db.session.add(booking)
        db.session.flush()
        update_slot_status(slot)
        notify(current_user.id, "Booking confirmed", f"Your {slot.examination.examination_name} slot is booked for {slot.exam_date:%d %b %Y} at {slot.start_time:%H:%M}.", "success")
        try:
            db.session.commit(); flash("Slot booked successfully.", "success")
        except Exception:
            db.session.rollback(); flash("The slot could not be booked. Please try again.", "danger")
    return redirect(url_for("student.examination_detail", exam_id=exam_id))


@student_bp.get("/bookings")
@roles_required("student")
def bookings():
    records = Booking.query.filter_by(student_id=current_user.id).order_by(Booking.booking_date.desc()).all()
    return render_template("student/bookings.html", bookings=records)


@student_bp.post("/bookings/<int:booking_id>/cancel")
@roles_required("student")
def cancel_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.student_id != current_user.id: abort(403)
    if booking.status != "booked" or not calendar_window_is_open(booking.slot.examination.slot_booking_start, booking.slot.examination.slot_booking_end):
        flash("This booking can no longer be cancelled.", "warning")
    else:
        booking.status = "cancelled"
        update_slot_status(booking.slot)
        notify(current_user.id, "Booking cancelled", f"Your booking for {booking.slot.examination.examination_name} was cancelled.", "info")
        db.session.commit(); flash("Booking cancelled and capacity restored.", "success")
    return redirect(url_for("student.bookings"))


@student_bp.get("/results")
@roles_required("student")
def results():
    records = Evaluation.query.join(Evaluation.booking).filter(Booking.student_id == current_user.id, Evaluation.evaluation_status == "published").order_by(Evaluation.published_at.desc()).all()
    return render_template("student/results.html", evaluations=records)


@student_bp.get("/results/<int:evaluation_id>")
@roles_required("student")
def result_detail(evaluation_id):
    evaluation = db.get_or_404(Evaluation, evaluation_id)
    if evaluation.booking.student_id != current_user.id or evaluation.evaluation_status != "published": abort(403)
    return render_template("student/result_detail.html", evaluation=evaluation)


@student_bp.get("/results/<int:evaluation_id>/scorecard")
@roles_required("student")
def scorecard(evaluation_id):
    evaluation = db.get_or_404(Evaluation, evaluation_id)
    if evaluation.booking.student_id != current_user.id or evaluation.evaluation_status != "published": abort(403)
    return send_file(scorecard_pdf(evaluation), mimetype="application/pdf", as_attachment=True, download_name=f"examdesk-scorecard-{evaluation.id}.pdf")


@student_bp.post("/notifications/<int:notification_id>/read")
@roles_required("student")
def read_notification(notification_id):
    note = db.get_or_404(Notification, notification_id)
    if note.user_id != current_user.id: abort(403)
    note.is_read = True; db.session.commit()
    return redirect(url_for("student.dashboard"))
