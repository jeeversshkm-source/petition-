from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ClerkProfile(Base):
    __tablename__ = "clerks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clerk_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    role_title: Mapped[str] = mapped_column(String(128))
    department: Mapped[str] = mapped_column(String(128))
    district: Mapped[str] = mapped_column(String(128))
    languages: Mapped[str] = mapped_column(String(128))
    email: Mapped[str] = mapped_column(String(128))
    shift: Mapped[str] = mapped_column(String(64), default="09:30 AM – 05:30 PM")


class DepartmentRoute(Base):
    __tablename__ = "department_routes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(192))


class EmailDispatchLog(Base):
    __tablename__ = "email_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    petition_id: Mapped[str] = mapped_column(String(32), index=True)
    department: Mapped[str] = mapped_column(String(128))
    recipient_email: Mapped[str] = mapped_column(String(192))
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    delivery_mode: Mapped[str] = mapped_column(String(64))
    status_detail: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class Petition(Base):
    __tablename__ = "petitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    petition_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    raw_text: Mapped[str] = mapped_column(Text)
    english_transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    language_detected: Mapped[str] = mapped_column(String(32))

    applicant_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    institution_or_office: Mapped[str | None] = mapped_column(String(192), nullable=True)

    category: Mapped[str] = mapped_column(String(64))
    scheme_name: Mapped[str] = mapped_column(String(128))
    sub_department: Mapped[str] = mapped_column(String(128))

    is_repeated: Mapped[bool] = mapped_column(Boolean, default=False)
    repeat_count: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text)

    priority_level: Mapped[str] = mapped_column(String(16))
    emergency_reason: Mapped[str] = mapped_column(Text)
    sla_deadline_days: Mapped[int] = mapped_column(Integer)
    recommended_action: Mapped[str] = mapped_column(Text)

    clerk_voice_over_script: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="Pending")
    processed_by_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    processed_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attachment_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    routed_email: Mapped[str | None] = mapped_column(String(192), nullable=True)
    email_status: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    def to_schema_dict(self) -> dict:
        """Return the exact triage JSON schema expected by clerks and API consumers."""
        return {
            "petition_id": self.petition_id,
            "language_detected": self.language_detected,
            "applicant_details": {
                "name": self.applicant_name,
                "location": self.location,
                "institution_or_office": self.institution_or_office,
            },
            "classification": {
                "category": self.category,
                "scheme_name": self.scheme_name,
                "sub_department": self.sub_department,
            },
            "grievance_status": {
                "is_repeated": self.is_repeated,
                "repeat_count": self.repeat_count,
                "summary": self.summary,
            },
            "urgency_and_sla": {
                "priority_level": self.priority_level,
                "emergency_reason": self.emergency_reason,
                "sla_deadline_days": self.sla_deadline_days,
                "recommended_action": self.recommended_action,
            },
            "clerk_voice_over_script": self.clerk_voice_over_script,
        }
