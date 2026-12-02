from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
import smtplib
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .extensions import db
from .models import Notification, User


def application_today():
    """Return today's calendar date in the configured academic timezone."""
    timezone_name = current_app.config["APPLICATION_TIMEZONE"]
    return datetime.now(ZoneInfo(timezone_name)).date()


def notify(user_id, title, message, notification_type="info"):
    db.session.add(Notification(user_id=user_id, title=title, message=message, notification_type=notification_type))
    user = db.session.get(User, user_id)
    if not user or not current_app.config.get("SMTP_HOST") or not current_app.config.get("SMTP_FROM"):
        return
    try:
        email = EmailMessage()
        email["Subject"] = f"ExamDesk: {title}"
        email["From"] = current_app.config["SMTP_FROM"]
        email["To"] = user.email
        email.set_content(f"{message}\n\nThis is an automated ExamDesk notification.")
        with smtplib.SMTP(current_app.config["SMTP_HOST"], current_app.config["SMTP_PORT"], timeout=8) as server:
            server.starttls()
            if current_app.config.get("SMTP_USERNAME"):
                server.login(current_app.config["SMTP_USERNAME"], current_app.config.get("SMTP_PASSWORD", ""))
            server.send_message(email)
    except (OSError, smtplib.SMTPException) as error:
        current_app.logger.warning("In-app notification stored but email was not sent: %s", error)


def calendar_window_is_open(start, end, on_date=None):
    """Check an inclusive academic period by calendar date, not clock time.

    Period fields remain DateTime columns for backward compatibility, but the
    portal advertises them as date periods. Existing timestamps therefore use
    only their date component: Dec 2 through Dec 4 is open for all of both
    boundary dates in the configured academic timezone.
    """
    if start is None or end is None:
        return False
    if isinstance(on_date, datetime):
        on_date = on_date.date()
    on_date = on_date or application_today()
    if not isinstance(on_date, date):
        raise TypeError("on_date must be a date or datetime")
    return start.date() <= on_date <= end.date()


def calendar_window_has_started(start, on_date=None):
    """Return whether a date-based academic period has started."""
    if start is None:
        return False
    if isinstance(on_date, datetime):
        on_date = on_date.date()
    on_date = on_date or application_today()
    if not isinstance(on_date, date):
        raise TypeError("on_date must be a date or datetime")
    return on_date >= start.date()


def booking_is_valid(slot, student_id):
    exam = slot.examination
    today = application_today()
    if exam.status != "open" or not calendar_window_is_open(exam.slot_booking_start, exam.slot_booking_end, today):
        return False, "Booking is not currently open for this examination."
    if slot.status not in {"open", "full"} or slot.exam_date < today:
        return False, "This slot is no longer available."
    if slot.available_seats <= 0:
        return False, "This slot is full."
    from .models import Booking
    duplicate = (Booking.query.join(Booking.slot)
                 .filter(Booking.student_id == student_id, Booking.status == "booked",
                         slot.__class__.examination_id == exam.id).first())
    if duplicate:
        return False, "You already have an active booking for this examination."
    return True, ""


def update_slot_status(slot):
    if slot.status == "cancelled":
        return
    slot.status = "full" if slot.available_seats <= 0 else "open"


def scorecard_pdf(evaluation):
    booking = evaluation.booking
    slot = booking.slot
    exam = slot.examination
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4, rightMargin=1.6 * cm, leftMargin=1.6 * cm, topMargin=1.5 * cm)
    styles = getSampleStyleSheet()
    story = [Paragraph("ExamDesk — Examination Scorecard", styles["Title"]), Spacer(1, 10)]
    intro = [
        ["Student", booking.student.full_name], ["Student email", booking.student.email],
        ["Course", f"{exam.course.course_code} — {exam.course.course_name}"],
        ["Examination", exam.examination_name], ["Examiner", slot.examiner.full_name],
        ["Slot", f"{slot.exam_date:%d %b %Y}, {slot.start_time:%H:%M}–{slot.end_time:%H:%M}"],
    ]
    table = Table(intro, colWidths=[4 * cm, 12.5 * cm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EAF0F7")), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("PADDING", (0, 0), (-1, -1), 6)]))
    story.extend([table, Spacer(1, 16), Paragraph("Criterion-wise evaluation", styles["Heading2"])])
    rows = [["Criterion", "Maximum", "Awarded", "Remarks"]]
    for detail in evaluation.details:
        rows.append([detail.rubric.criterion_name, str(detail.rubric.maximum_marks), str(detail.marks_awarded), detail.remarks or "—"])
    rows.append(["Total", str(exam.maximum_marks), str(evaluation.total_marks), "Published"])
    marks = Table(rows, colWidths=[6 * cm, 2.2 * cm, 2.2 * cm, 6.1 * cm], repeatRows=1)
    marks.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324D")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EAF0F7")), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("PADDING", (0, 0), (-1, -1), 6)]))
    story.extend([marks, Spacer(1, 14), Paragraph(f"<b>Examiner remarks:</b> {evaluation.remarks or '—'}", styles["BodyText"])])
    document.build(story)
    stream.seek(0)
    return stream
