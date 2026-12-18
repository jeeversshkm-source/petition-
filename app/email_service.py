from datetime import datetime, timezone
from email.message import EmailMessage
import json
from pathlib import Path
import smtplib
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.database import DATA_DIR
from app.models import DepartmentRoute, EmailDispatchLog, Petition
from app.triage import _load_env_key

SMTP_CONFIG_PATH = DATA_DIR / "smtp_config.json"

DEFAULT_DEPARTMENT_EMAILS = {
    "Higher Education & Skill Development Cell": "highered.cell@gov-triage.example",
    "Social Welfare & Higher Education Desk": "socialwelfare.desk@gov-triage.example",
    "Women Welfare & Revenue Desk": "womenwelfare.desk@gov-triage.example",
    "Agriculture & Farmers Welfare Desk": "agriculture.desk@gov-triage.example",
    "Public Health & Insurance Cell": "health.insurance@gov-triage.example",
    "Rural & Urban Housing Cell": "housing.cell@gov-triage.example",
    "Central Scholarship & Minority/SC-ST Cell": "scholarship.cell@gov-triage.example",
    "Rural Development & Panchayat Raj Desk": "ruraldev.desk@gov-triage.example",
    "Municipal Water & Public Health Desk": "municipal.water@gov-triage.example",
    "Revenue & Land Records Desk": "revenue.land@gov-triage.example",
    "Public Grievance & RTI Cell": "rti.grievance@gov-triage.example",
    "General Grievance & Collectorate Desk": "collectorate.desk@gov-triage.example",
}


def seed_department_routes(db: Session) -> None:
    existing = {r.department_name for r in db.query(DepartmentRoute).all()}
    added = False
    for dept, email in DEFAULT_DEPARTMENT_EMAILS.items():
        if dept not in existing:
            db.add(DepartmentRoute(department_name=dept, email=email))
            added = True
    if added:
        db.commit()


def get_department_email(db: Session, department_name: str) -> str:
    route = (
        db.query(DepartmentRoute)
        .filter(DepartmentRoute.department_name == department_name)
        .first()
    )
    if route and route.email:
        return route.email.strip()
    return DEFAULT_DEPARTMENT_EMAILS.get(
        department_name,
        DEFAULT_DEPARTMENT_EMAILS["General Grievance & Collectorate Desk"],
    )


def get_smtp_config() -> dict:
    """Load SMTP settings from data/smtp_config.json with .env fallback."""
    file_cfg: dict = {}
    if SMTP_CONFIG_PATH.exists():
        try:
            file_cfg = json.loads(SMTP_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            file_cfg = {}

    host = (file_cfg.get("smtp_host") or _load_env_key("SMTP_HOST") or "").strip()
    port_raw = str(file_cfg.get("smtp_port") or _load_env_key("SMTP_PORT") or "587").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    user = (file_cfg.get("smtp_user") or _load_env_key("SMTP_USER") or "").strip()
    password = (file_cfg.get("smtp_pass") or _load_env_key("SMTP_PASS") or "").strip()
    sender = (file_cfg.get("smtp_from") or _load_env_key("SMTP_FROM") or user or "triage-bot@gov-triage.local").strip()

    return {
        "smtp_host": host,
        "smtp_port": port,
        "smtp_user": user,
        "smtp_pass": password,
        "smtp_from": sender,
        "configured": bool(host and user and password),
    }


def save_smtp_config(
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_pass: str,
    smtp_from: str,
) -> dict:
    existing = get_smtp_config()
    final_pass = smtp_pass.strip() if smtp_pass.strip() else existing["smtp_pass"]
    payload = {
        "smtp_host": smtp_host.strip(),
        "smtp_port": max(1, min(int(smtp_port), 65535)),
        "smtp_user": smtp_user.strip(),
        "smtp_pass": final_pass,
        "smtp_from": (smtp_from or smtp_user).strip(),
    }
    SMTP_CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return get_smtp_config()


def compose_department_email(petition: Petition, recipient_email: str) -> tuple[str, str]:
    repeat_text = (
        f"YES (Repeat #{petition.repeat_count})"
        if petition.is_repeated
        else "No (New Petition)"
    )
    subject = (
        f"[{petition.priority_level}] {petition.petition_id} — "
        f"{petition.scheme_name} | {petition.sub_department}"
    )
    transcript = petition.english_transcript or petition.raw_text
    body = (
        f"Dear {petition.sub_department} Team,\n\n"
        f"An incoming citizen petition has been automatically analyzed by the AI Grievance Triage Engine "
        f"and routed to your desk for action.\n\n"
        f"--- TRIAGE DETAILS ---\n"
        f"Petition ID        : {petition.petition_id}\n"
        f"Priority Level     : {petition.priority_level} (Target SLA: {petition.sla_deadline_days} days)\n"
        f"Repeated Complaint : {repeat_text}\n"
        f"Language Detected  : {petition.language_detected}\n"
        f"Scheme / Category  : {petition.scheme_name} ({petition.category})\n"
        f"Applicant Name     : {petition.applicant_name or 'Not specified'}\n"
        f"Location           : {petition.location or 'Not specified'}\n"
        f"Institution/Office : {petition.institution_or_office or 'Not specified'}\n"
        f"Emergency Reason   : {petition.emergency_reason}\n"
        f"Recommended Action : {petition.recommended_action}\n\n"
        f"--- TRANSCRIBED PETITION (WHAT APPLICANT WROTE) ---\n"
        f"{transcript}\n\n"
        f"--- ORIGINAL SUBMISSION ---\n"
        f"{petition.raw_text}\n\n"
        f"Regards,\n"
        f"AI Grievance & Petition Triage Assistant\n"
        f"Routed To: {recipient_email}\n"
    )
    return subject, body


def dispatch_department_email(
    db: Session,
    petition: Petition,
    override_email: str | None = None,
) -> dict:
    """Send or outbox-log an email to the routed department without throwing unhandled errors."""
    seed_department_routes(db)
    recipient = (override_email or "").strip() or get_department_email(db, petition.sub_department)
    subject, body = compose_department_email(petition, recipient)
    mailto_url = f"mailto:{quote(recipient)}?subject={quote(subject)}&body={quote(body[:1400])}"

    cfg = get_smtp_config()
    now = datetime.now(timezone.utc)

    if cfg["configured"]:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = cfg["smtp_from"]
        msg["To"] = recipient
        msg.set_content(body)
        try:
            if cfg["smtp_port"] == 465:
                with smtplib.SMTP_SSL(cfg["smtp_host"], cfg["smtp_port"], timeout=6) as server:
                    server.login(cfg["smtp_user"], cfg["smtp_pass"])
                    server.send_message(msg)
            else:
                with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=6) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(cfg["smtp_user"], cfg["smtp_pass"])
                    server.send_message(msg)
            delivery_mode = "SMTP Sent"
            status_detail = f"Delivered via {cfg['smtp_host']} to {recipient}"
            email_status = f"Sent to {recipient}"
        except Exception as exc:
            delivery_mode = "SMTP Fallback (Logged)"
            status_detail = f"SMTP error ({type(exc).__name__}: {exc}). Saved in Outbox for manual/mailto send."
            email_status = f"Outbox Fallback ({recipient})"
    else:
        delivery_mode = "Outbox Ready (No SMTP Configured)"
        status_detail = (
            f"Prepared and logged for {recipient}. Configure SMTP in Settings to send live emails, "
            f"or click 'Open in Mail App'."
        )
        email_status = f"Outbox Ready ({recipient})"

    log = EmailDispatchLog(
        petition_id=petition.petition_id,
        department=petition.sub_department,
        recipient_email=recipient,
        subject=subject,
        body=body,
        delivery_mode=delivery_mode,
        status_detail=status_detail,
        sent_at=now,
    )
    db.add(log)

    petition.routed_email = recipient
    petition.email_status = email_status
    petition.email_sent_at = now
    db.commit()

    return {
        "ok": True,
        "petition_id": petition.petition_id,
        "department": petition.sub_department,
        "recipient_email": recipient,
        "subject": subject,
        "body": body,
        "delivery_mode": delivery_mode,
        "status_detail": status_detail,
        "email_status": email_status,
        "mailto_url": mailto_url,
    }
