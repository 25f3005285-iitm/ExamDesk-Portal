from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from .decorators import roles_required
from .extensions import db
from .models import Booking, Evaluation, EvaluationDetail, Examination, ExaminationSlot
from .services import application_today, calendar_window_has_started, calendar_window_is_open, update_slot_status

examiner_bp = Blueprint("examiner", __name__)


@examiner_bp.get("/")
@roles_required("examiner")
def dashboard():
    assigned = list(current_user.assigned_examinations)
    slots = ExaminationSlot.query.filter_by(examiner_id=current_user.id).order_by(ExaminationSlot.exam_date, ExaminationSlot.start_time).all()
    booked = Booking.query.join(Booking.slot).filter(ExaminationSlot.examiner_id == current_user.id, Booking.status == "booked").all()
    pending = [b for b in booked if not b.evaluation]
    return render_template("examiner/dashboard.html", assigned=assigned, slots=slots, booked=booked, pending=pending)


def _my_slot(slot_id):
    slot = db.get_or_404(ExaminationSlot, slot_id)
    from flask_login import current_user
    if slot.examiner_id != current_user.id:
        abort(403)
    return slot


@examiner_bp.route("/slots", methods=["GET", "POST"])
@roles_required("examiner")
def slots():
    exams = current_user.assigned_examinations
    if request.method == "POST":
        try:
            exam = db.get_or_404(Examination, int(request.form.get("examination_id", 0)))
            if exam not in exams: abort(403)
            if not calendar_window_is_open(exam.slot_creation_start, exam.slot_creation_end):
                raise ValueError("Slot creation is not currently open for this examination.")
            date = datetime.strptime(request.form.get("exam_date", ""), "%Y-%m-%d").date()
            start = datetime.strptime(request.form.get("start_time", ""), "%H:%M").time()
            end = datetime.strptime(request.form.get("end_time", ""), "%H:%M").time()
            capacity = int(request.form.get("maximum_capacity", "0"))
            if date < application_today() or start >= end or capacity < 1:
                raise ValueError("Use a future date, an end time after start time, and a capacity of at least one.")
            overlaps = ExaminationSlot.query.filter_by(examiner_id=current_user.id, exam_date=date).filter(ExaminationSlot.start_time < end, ExaminationSlot.end_time > start, ExaminationSlot.status != "cancelled").first()
            if overlaps: raise ValueError("This overlaps with one of your existing slots.")
            db.session.add(ExaminationSlot(examination=exam, examiner=current_user, exam_date=date, start_time=start, end_time=end, maximum_capacity=capacity))
            db.session.commit(); flash("Slot created.", "success")
        except (ValueError, TypeError) as error:
            flash(str(error), "danger")
        return redirect(url_for("examiner.slots"))
    my_slots = ExaminationSlot.query.filter_by(examiner_id=current_user.id).order_by(ExaminationSlot.exam_date, ExaminationSlot.start_time).all()
    return render_template("examiner/slots.html", exams=exams, slots=my_slots)


@examiner_bp.post("/slots/<int:slot_id>/cancel")
@roles_required("examiner")
def cancel_slot(slot_id):
    slot = _my_slot(slot_id)
    if calendar_window_has_started(slot.examination.slot_booking_start) or slot.active_booking_count:
        flash("Slots cannot be changed after booking begins or after students book them.", "warning")
    else:
        slot.status = "cancelled"; db.session.commit(); flash("Slot cancelled.", "success")
    return redirect(url_for("examiner.slots"))


@examiner_bp.post("/slots/<int:slot_id>/edit")
@roles_required("examiner")
def edit_slot(slot_id):
    slot = _my_slot(slot_id)
    if calendar_window_has_started(slot.examination.slot_booking_start):
        flash("Slots cannot be changed after booking begins.", "warning")
        return redirect(url_for("examiner.slots"))
    try:
        date = datetime.strptime(request.form.get("exam_date", ""), "%Y-%m-%d").date()
        start = datetime.strptime(request.form.get("start_time", ""), "%H:%M").time()
        end = datetime.strptime(request.form.get("end_time", ""), "%H:%M").time()
        capacity = int(request.form.get("maximum_capacity", "0"))
        if date < application_today() or start >= end or capacity < slot.active_booking_count:
            raise ValueError("Use a future date, valid times, and capacity no lower than existing bookings.")
        overlaps = ExaminationSlot.query.filter_by(examiner_id=current_user.id, exam_date=date).filter(ExaminationSlot.id != slot.id, ExaminationSlot.start_time < end, ExaminationSlot.end_time > start, ExaminationSlot.status != "cancelled").first()
        if overlaps:
            raise ValueError("This overlaps with one of your existing slots.")
        slot.exam_date, slot.start_time, slot.end_time, slot.maximum_capacity = date, start, end, capacity
        update_slot_status(slot)
        db.session.commit(); flash("Slot updated.", "success")
    except (ValueError, TypeError) as error:
        flash(str(error), "danger")
    return redirect(url_for("examiner.slots"))


@examiner_bp.post("/slots/<int:slot_id>/delete")
@roles_required("examiner")
def delete_slot(slot_id):
    slot = _my_slot(slot_id)
    if calendar_window_has_started(slot.examination.slot_booking_start) or slot.bookings:
        flash("Only unbooked slots can be deleted before booking begins.", "warning")
    else:
        db.session.delete(slot); db.session.commit(); flash("Slot deleted.", "success")
    return redirect(url_for("examiner.slots"))


@examiner_bp.get("/bookings")
@roles_required("examiner")
def bookings():
    records = Booking.query.join(Booking.slot).filter(ExaminationSlot.examiner_id == current_user.id).order_by(ExaminationSlot.exam_date).all()
    return render_template("examiner/bookings.html", bookings=records)


@examiner_bp.route("/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@roles_required("examiner")
def evaluate(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.slot.examiner_id != current_user.id or booking.status != "booked": abort(403)
    if booking.evaluation:
        flash("This booking has already been evaluated.", "warning")
        return redirect(url_for("examiner.bookings"))
    rubrics = booking.slot.examination.rubrics
    if not rubrics:
        flash("The administrator must configure a rubric before evaluation.", "warning")
        return redirect(url_for("examiner.bookings"))
    if request.method == "POST":
        details, total = [], Decimal("0")
        try:
            for rubric in rubrics:
                try:
                    marks = Decimal(request.form.get(f"marks_{rubric.id}", ""))
                except InvalidOperation:
                    raise ValueError(f"Enter valid marks for {rubric.criterion_name}.")
                if marks < 0 or marks > rubric.maximum_marks:
                    raise ValueError(f"Marks for {rubric.criterion_name} must be between 0 and {rubric.maximum_marks}.")
                total += marks
                details.append((rubric, marks, request.form.get(f"remarks_{rubric.id}", "").strip()))
            if total > booking.slot.examination.maximum_marks:
                raise ValueError("Total marks cannot exceed the examination maximum.")
            evaluation = Evaluation(booking=booking, examiner=current_user, total_marks=total, remarks=request.form.get("remarks", "").strip())
            db.session.add(evaluation)
            for rubric, marks, remarks in details:
                db.session.add(EvaluationDetail(evaluation=evaluation, rubric=rubric, marks_awarded=marks, remarks=remarks))
            db.session.commit(); flash("Evaluation submitted. An administrator can now publish it.", "success")
            return redirect(url_for("examiner.bookings"))
        except ValueError as error:
            flash(str(error), "danger")
    return render_template("examiner/evaluate.html", booking=booking, rubrics=rubrics)
