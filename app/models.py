from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager


examiner_assignments = db.Table(
    "examiner_assignments",
    db.Column("examiner_id", db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("examination_id", db.Integer, db.ForeignKey("examinations.id", ondelete="CASCADE"), primary_key=True),
)


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    contact_number = db.Column(db.String(30), nullable=False)
    department = db.Column(db.String(120), nullable=False)
    account_status = db.Column(db.String(20), nullable=False, default="active", index=True)
    slots = db.relationship("ExaminationSlot", back_populates="examiner", foreign_keys="ExaminationSlot.examiner_id")
    bookings = db.relationship("Booking", back_populates="student", foreign_keys="Booking.student_id")
    evaluations = db.relationship("Evaluation", back_populates="examiner", foreign_keys="Evaluation.examiner_id")
    notifications = db.relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    assigned_examinations = db.relationship("Examination", secondary=examiner_assignments, back_populates="assigned_examiners")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self):
        return self.account_status == "active"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class Course(TimestampMixin, db.Model):
    __tablename__ = "courses"
    id = db.Column(db.Integer, primary_key=True)
    course_code = db.Column(db.String(30), nullable=False, unique=True, index=True)
    course_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    examinations = db.relationship("Examination", back_populates="course", cascade="all, delete-orphan")


class Examination(TimestampMixin, db.Model):
    __tablename__ = "examinations"
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False, index=True)
    examination_name = db.Column(db.String(200), nullable=False, index=True)
    examination_type = db.Column(db.String(50), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False, default="")
    duration = db.Column(db.Integer, nullable=False)
    maximum_marks = db.Column(db.Numeric(7, 2), nullable=False)
    slot_creation_start = db.Column(db.DateTime, nullable=False)
    slot_creation_end = db.Column(db.DateTime, nullable=False)
    slot_booking_start = db.Column(db.DateTime, nullable=False)
    slot_booking_end = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft", index=True)
    course = db.relationship("Course", back_populates="examinations")
    rubrics = db.relationship("ExaminationRubric", back_populates="examination", cascade="all, delete-orphan", order_by="ExaminationRubric.id")
    slots = db.relationship("ExaminationSlot", back_populates="examination", cascade="all, delete-orphan")
    assigned_examiners = db.relationship("User", secondary=examiner_assignments, back_populates="assigned_examinations")

    @property
    def rubric_maximum(self):
        return sum(float(r.maximum_marks) for r in self.rubrics)


class ExaminationRubric(db.Model):
    __tablename__ = "examination_rubrics"
    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(db.Integer, db.ForeignKey("examinations.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    maximum_marks = db.Column(db.Numeric(7, 2), nullable=False)
    weightage = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    examination = db.relationship("Examination", back_populates="rubrics")
    evaluation_details = db.relationship("EvaluationDetail", back_populates="rubric")


class ExaminationSlot(TimestampMixin, db.Model):
    __tablename__ = "examination_slots"
    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(db.Integer, db.ForeignKey("examinations.id", ondelete="CASCADE"), nullable=False, index=True)
    examiner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    exam_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    maximum_capacity = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    examination = db.relationship("Examination", back_populates="slots")
    examiner = db.relationship("User", back_populates="slots", foreign_keys=[examiner_id])
    bookings = db.relationship("Booking", back_populates="slot")

    @property
    def active_booking_count(self):
        return sum(1 for booking in self.bookings if booking.status == "booked")

    @property
    def available_seats(self):
        return max(0, self.maximum_capacity - self.active_booking_count)


class Booking(db.Model):
    __tablename__ = "bookings"
    __table_args__ = (db.UniqueConstraint("student_id", "slot_id", name="uq_student_slot"),)
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    slot_id = db.Column(db.Integer, db.ForeignKey("examination_slots.id", ondelete="RESTRICT"), nullable=False, index=True)
    booking_date = db.Column(db.DateTime, nullable=False, default=utcnow)
    status = db.Column(db.String(20), nullable=False, default="booked", index=True)
    student = db.relationship("User", back_populates="bookings", foreign_keys=[student_id])
    slot = db.relationship("ExaminationSlot", back_populates="bookings")
    evaluation = db.relationship("Evaluation", back_populates="booking", uselist=False, cascade="all, delete-orphan")


class Evaluation(db.Model):
    __tablename__ = "evaluations"
    __table_args__ = (db.UniqueConstraint("booking_id", name="uq_evaluation_booking"),)
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, index=True)
    examiner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    total_marks = db.Column(db.Numeric(7, 2), nullable=False)
    remarks = db.Column(db.Text, nullable=False, default="")
    evaluation_status = db.Column(db.String(20), nullable=False, default="submitted", index=True)
    evaluated_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    published_at = db.Column(db.DateTime)
    booking = db.relationship("Booking", back_populates="evaluation")
    examiner = db.relationship("User", back_populates="evaluations", foreign_keys=[examiner_id])
    details = db.relationship("EvaluationDetail", back_populates="evaluation", cascade="all, delete-orphan")


class EvaluationDetail(db.Model):
    __tablename__ = "evaluation_details"
    id = db.Column(db.Integer, primary_key=True)
    evaluation_id = db.Column(db.Integer, db.ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True)
    rubric_id = db.Column(db.Integer, db.ForeignKey("examination_rubrics.id", ondelete="RESTRICT"), nullable=False)
    marks_awarded = db.Column(db.Numeric(7, 2), nullable=False)
    remarks = db.Column(db.Text, nullable=False, default="")
    evaluation = db.relationship("Evaluation", back_populates="details")
    rubric = db.relationship("ExaminationRubric", back_populates="evaluation_details")


class Notification(TimestampMixin, db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(30), nullable=False, default="info")
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    user = db.relationship("User", back_populates="notifications")
