from contextlib import asynccontextmanager
import hashlib
import json
from pathlib import Path
import re
import uuid

from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.database import AUDIO_DIR, Base, DATA_DIR, SessionLocal, UPLOADS_DIR, engine, ensure_petition_columns, get_db
from app.email_service import (
    compose_department_email,
    dispatch_department_email,
    get_department_email,
    get_smtp_config,
    save_smtp_config,
    seed_department_routes,
)
from app.extractor import extract_text_from_file
from app.ml_engine import get_ml_engine
from app.models import ClerkProfile, DepartmentRoute, EmailDispatchLog, Petition
from app.triage import SLA_CONFIG, _load_env_key, analyze_petition_with_meta, detect_language
from app.voice import clean_for_speech, synthesize_mp3, transcribe_to_english

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

CONTENT_TYPE_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "application/pdf": ".pdf",
    "text/plain": ".txt",
}


def _hash_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _deduplicate_db(db: Session) -> int:
    """Remove any identical-content duplicate rows keeping the earliest entry."""
    rows = db.query(Petition).order_by(Petition.id).all()
    seen_hashes: set[str] = set()
    removed = 0
    for row in rows:
        t_hash = row.text_hash or _hash_text(row.raw_text)
        row.text_hash = t_hash
        if t_hash in seen_hashes:
            db.delete(row)
            removed += 1
        else:
            seen_hashes.add(t_hash)
    if removed or rows:
        db.commit()
    return removed


def _seed_clerks(db: Session) -> None:
    if db.query(ClerkProfile).count() > 0:
        return
    clerks = [
        ClerkProfile(
            clerk_id="CLK-101",
            full_name="Meenakshi Sundaram",
            role_title="Senior Grievance Triage Clerk",
            department="Higher Education & Skill Development Cell",
            district="Tiruvallur & Chennai",
            languages="English, Tamil",
            email="meenakshi.s@gov-triage.in",
            shift="09:30 AM – 05:30 PM",
        ),
        ClerkProfile(
            clerk_id="CLK-102",
            full_name="Arjun Verma",
            role_title="Central Schemes Desk Clerk",
            department="Agriculture & Farmers Welfare Desk",
            district="Varanasi",
            languages="English, Hindi",
            email="arjun.verma@gov-triage.in",
            shift="10:00 AM – 06:00 PM",
        ),
        ClerkProfile(
            clerk_id="CLK-103",
            full_name="K. Sravani",
            role_title="Municipal & Welfare Triage Officer",
            department="Municipal Water & Public Health Desk",
            district="Krishna & Vijayawada",
            languages="English, Telugu",
            email="k.sravani@gov-triage.in",
            shift="09:00 AM – 05:00 PM",
        ),
    ]
    db.add_all(clerks)
    db.commit()


def _seed_initial_data(db: Session) -> None:
    """Seed realistic starter records once with unique content per case."""
    if db.query(Petition).count() > 0:
        _deduplicate_db(db)
        return

    seeds = [
        (
            "GP2026-001001",
            "Respected Sir, I am R. Lakshmi from Tiruvallur district. I applied for Naan Mudhalvan higher education support two months ago and have not received an update yet.",
            "Respected Sir, I am R. Lakshmi from Tiruvallur district. I applied for Naan Mudhalvan higher education support two months ago and have not received an update yet.",
            "Processed",
            "CLK-101",
            "Meenakshi Sundaram",
        ),
        (
            "GP2026-001002",
            "அனுப்புநர்: க. பிரியா, அரசு பொறியியல் கல்லூரி, சேலம். நான் முதல்வன் மற்றும் புதுமைப் பெண் திட்ட உதவித்தொகை 4 மாதங்களாக நிலுவையில் உள்ளது.",
            "From: K. Priya, Government Engineering College, Salem. Naan Mudhalvan and Pudhumai Penn scheme stipend has been pending for 4 months.",
            "Pending",
            None,
            None,
        ),
        (
            "GP2026-001003",
            "सेवा में, मैं रामेश्वर यादव, वाराणसी जिले से हूँ। मेरी पीएम-किसान सम्मान निधि की किस्त पिछले 2 महीनों से बैंक केवाईसी त्रुटि के कारण रुकी हुई है।",
            "To Sir, I am Rameshwar Yadav from Varanasi district. My PM-KISAN Samman Nidhi installment has been stuck for the last 2 months due to a bank KYC error.",
            "Pending",
            None,
            None,
        ),
        (
            "GP2026-001004",
            "అయ్యా, నేను కృష్ణ జిల్లా విజయవాడ నుండి సురేష్ మాట్లాడుతున్నాను. మా వార్డులో తాగునీటి పైప్‌లైన్ పగిలిపోయి మురుగునీరు కలుస్తోంది. పిల్లలకు జ్వరాలు వస్తున్నాయి.",
            "Sir, I am Suresh from Vijayawada, Krishna District. A broken drinking water pipeline in our ward is leaking sewage, causing fever among children.",
            "Pending",
            None,
            None,
        ),
    ]

    for pid, text, transcript, status, proc_id, proc_name in seeds:
        existing = db.query(Petition).all()
        result, _ = analyze_petition_with_meta(
            text=text,
            petition_id=pid,
            existing_petitions=existing,
            english_transcript=transcript,
        )
        dept_email = get_department_email(db, result.classification.sub_department)
        record = Petition(
            petition_id=pid,
            raw_text=text,
            english_transcript=transcript,
            text_hash=_hash_text(text),
            language_detected=result.language_detected,
            applicant_name=result.applicant_details.name,
            location=result.applicant_details.location,
            institution_or_office=result.applicant_details.institution_or_office,
            category=result.classification.category,
            scheme_name=result.classification.scheme_name,
            sub_department=result.classification.sub_department,
            is_repeated=result.grievance_status.is_repeated,
            repeat_count=result.grievance_status.repeat_count,
            summary=result.grievance_status.summary,
            priority_level=result.urgency_and_sla.priority_level,
            emergency_reason=result.urgency_and_sla.emergency_reason,
            sla_deadline_days=result.urgency_and_sla.sla_deadline_days,
            recommended_action=result.urgency_and_sla.recommended_action,
            clerk_voice_over_script=result.clerk_voice_over_script,
            status=status,
            processed_by_id=proc_id,
            processed_by_name=proc_name,
            routed_email=dept_email,
            email_status="Outbox Ready",
        )
        db.add(record)
        db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_petition_columns()
    get_ml_engine()
    db = SessionLocal()
    try:
        seed_department_routes(db)
        _seed_clerks(db)
        _seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Government Grievance AI — Petition Triage Assistant",
    lifespan=lifespan,
)


def _ensure_transcript(petition: Petition, db: Session) -> str:
    if petition.english_transcript:
        return petition.english_transcript
    transcript = transcribe_to_english(petition.raw_text, petition.language_detected)
    petition.english_transcript = transcript
    db.commit()
    return transcript


def _get_active_clerk(db: Session, active_clerk_id: str | None) -> ClerkProfile:
    if active_clerk_id:
        found = db.query(ClerkProfile).filter(ClerkProfile.clerk_id == active_clerk_id).first()
        if found:
            return found
    first = db.query(ClerkProfile).order_by(ClerkProfile.id).first()
    if first:
        return first
    _seed_clerks(db)
    return db.query(ClerkProfile).order_by(ClerkProfile.id).first()


def _compute_pending_kpis(db: Session) -> dict:
    pending_q = db.query(Petition).filter(Petition.status == "Pending")
    return {
        "pending_total": pending_q.count(),
        "pending_critical": pending_q.filter(Petition.priority_level == "CRITICAL").count(),
        "pending_high": pending_q.filter(Petition.priority_level == "HIGH").count(),
        "pending_repeated": pending_q.filter(Petition.is_repeated.is_(True)).count(),
    }


def _compute_overall_kpis(db: Session) -> dict:
    total = db.query(Petition).count()
    critical = db.query(Petition).filter(Petition.priority_level == "CRITICAL").count()
    pending = db.query(Petition).filter(Petition.status == "Pending").count()
    resolved = db.query(Petition).filter(Petition.status == "Processed").count()
    return {
        "total": total,
        "critical": critical,
        "pending": pending,
        "resolved": resolved,
    }


def _next_petition_id(db: Session) -> str:
    last = db.query(Petition).order_by(desc(Petition.id)).first()
    next_num = 1001
    if last and last.petition_id.startswith("GP2026-"):
        try:
            next_num = int(last.petition_id.split("-")[1]) + 1
        except ValueError:
            next_num = db.query(Petition).count() + 1001
    candidate = f"GP2026-{next_num:06d}"
    while db.query(Petition).filter(Petition.petition_id == candidate).first():
        next_num += 1
        candidate = f"GP2026-{next_num:06d}"
    return candidate


def _pending_queue(db: Session) -> list[dict]:
    rows = (
        db.query(Petition)
        .filter(Petition.status == "Pending")
        .order_by(desc(Petition.id))
        .limit(8)
        .all()
    )
    return [
        {
            "petition_id": r.petition_id,
            "applicant_name": r.applicant_name or "Unnamed",
            "language": r.language_detected,
            "scheme_name": r.scheme_name,
            "priority_level": r.priority_level,
            "status": r.status,
        }
        for r in rows
    ]


def _save_upload_file(file: UploadFile) -> tuple[str, Path]:
    orig = Path(file.filename or "pasted_image").name
    safe_base = re.sub(r"[^A-Za-z0-9._-]", "_", orig)
    if "." not in safe_base:
        ext = CONTENT_TYPE_EXT.get((file.content_type or "").lower(), ".png")
        safe_base = f"{safe_base}{ext}"
    saved_filename = f"{uuid.uuid4().hex[:8]}_{safe_base}"
    dest_path = UPLOADS_DIR / saved_filename
    return saved_filename, dest_path


def _email_preview_dict(db: Session, petition: Petition) -> dict:
    recipient = petition.routed_email or get_department_email(db, petition.sub_department)
    subject, body = compose_department_email(petition, recipient)
    from urllib.parse import quote

    return {
        "recipient_email": recipient,
        "email_status": petition.email_status or "Not Dispatched",
        "subject": subject,
        "body": body,
        "mailto_url": f"mailto:{quote(recipient)}?subject={quote(subject)}&body={quote(body[:1400])}",
    }


@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    latest_pending = (
        db.query(Petition)
        .filter(Petition.status == "Pending")
        .order_by(desc(Petition.id))
        .first()
    )
    kpis = _compute_pending_kpis(db)
    clerk = _get_active_clerk(db, active_clerk_id)
    all_clerks = db.query(ClerkProfile).order_by(ClerkProfile.id).all()

    transcript = _ensure_transcript(latest_pending, db) if latest_pending else ""

    initial_payload = {
        "triage": latest_pending.to_schema_dict() if latest_pending else None,
        "status": latest_pending.status if latest_pending else "Pending",
        "raw_text": clean_for_speech(latest_pending.raw_text) if latest_pending else "",
        "english_transcript": transcript,
        "attachment": latest_pending.attachment_filename if latest_pending else None,
        "email_info": _email_preview_dict(db, latest_pending) if latest_pending else None,
        "queue": _pending_queue(db),
        "meta": {
            "engine": "OpenAI (gpt-4o-mini)" if _load_env_key("OPENAI_API_KEY") else "ML + Multilingual Vector Engine",
            "matched_ids": [],
        },
    }
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "kpis": kpis,
            "clerk": clerk,
            "all_clerks": all_clerks,
            "initial_json": json.dumps(initial_payload),
            "active_nav": "dashboard",
        },
    )


@app.get("/cases", response_class=HTMLResponse)
def cases_page(
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    petitions = db.query(Petition).order_by(desc(Petition.id)).all()
    clerk = _get_active_clerk(db, active_clerk_id)
    all_clerks = db.query(ClerkProfile).order_by(ClerkProfile.id).all()
    return templates.TemplateResponse(
        request=request,
        name="cases.html",
        context={
            "petitions": petitions,
            "kpis": _compute_overall_kpis(db),
            "clerk": clerk,
            "all_clerks": all_clerks,
            "active_nav": "cases",
        },
    )


@app.get("/reports", response_class=HTMLResponse)
def reports_page(
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    kpis = _compute_overall_kpis(db)
    clerk = _get_active_clerk(db, active_clerk_id)
    all_clerks = db.query(ClerkProfile).order_by(ClerkProfile.id).all()
    by_priority = dict(
        db.query(Petition.priority_level, func.count(Petition.id))
        .group_by(Petition.priority_level)
        .all()
    )
    by_language = dict(
        db.query(Petition.language_detected, func.count(Petition.id))
        .group_by(Petition.language_detected)
        .all()
    )
    by_category = dict(
        db.query(Petition.category, func.count(Petition.id))
        .group_by(Petition.category)
        .all()
    )
    by_scheme = (
        db.query(Petition.scheme_name, func.count(Petition.id))
        .group_by(Petition.scheme_name)
        .order_by(desc(func.count(Petition.id)))
        .all()
    )
    by_clerk = (
        db.query(Petition.processed_by_name, func.count(Petition.id))
        .filter(Petition.status == "Processed")
        .group_by(Petition.processed_by_name)
        .all()
    )
    repeated_count = db.query(Petition).filter(Petition.is_repeated.is_(True)).count()
    ml_metrics = get_ml_engine().metrics_summary()
    email_logs = db.query(EmailDispatchLog).order_by(desc(EmailDispatchLog.id)).limit(10).all()

    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={
            "kpis": kpis,
            "clerk": clerk,
            "all_clerks": all_clerks,
            "repeated_count": repeated_count,
            "by_priority": by_priority,
            "by_language": by_language,
            "by_category": by_category,
            "by_scheme": by_scheme,
            "by_clerk": by_clerk,
            "ml_metrics": ml_metrics,
            "email_logs": email_logs,
            "active_nav": "reports",
        },
    )


@app.get("/profile", response_class=HTMLResponse)
def profile_page(
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    clerk = _get_active_clerk(db, active_clerk_id)
    all_clerks = db.query(ClerkProfile).order_by(ClerkProfile.id).all()
    processed_cases = (
        db.query(Petition)
        .filter(Petition.processed_by_id == clerk.clerk_id)
        .order_by(desc(Petition.id))
        .all()
    )
    pending_count = db.query(Petition).filter(Petition.status == "Pending").count()
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={
            "clerk": clerk,
            "all_clerks": all_clerks,
            "processed_cases": processed_cases,
            "processed_count": len(processed_cases),
            "pending_count": pending_count,
            "active_nav": "profile",
        },
    )


@app.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    seed_department_routes(db)
    clerk = _get_active_clerk(db, active_clerk_id)
    all_clerks = db.query(ClerkProfile).order_by(ClerkProfile.id).all()
    routes = db.query(DepartmentRoute).order_by(DepartmentRoute.department_name).all()
    smtp_cfg = get_smtp_config()
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "kpis": _compute_overall_kpis(db),
            "clerk": clerk,
            "all_clerks": all_clerks,
            "sla_config": SLA_CONFIG,
            "routes": routes,
            "smtp_cfg": smtp_cfg,
            "ml_metrics": get_ml_engine().metrics_summary(),
            "openai_configured": bool(_load_env_key("OPENAI_API_KEY")),
            "active_nav": "settings",
        },
    )


@app.get("/petitions/{petition_id}", response_class=HTMLResponse)
def petition_detail(
    petition_id: str,
    request: Request,
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")
    _ensure_transcript(petition, db)
    clerk = _get_active_clerk(db, active_clerk_id)
    email_preview = _email_preview_dict(db, petition)
    return templates.TemplateResponse(
        request=request,
        name="detail.html",
        context={
            "petition": petition,
            "clerk": clerk,
            "email_preview": email_preview,
            "schema_json": json.dumps(petition.to_schema_dict(), indent=2, ensure_ascii=False),
            "active_nav": "cases",
        },
    )


@app.get("/uploads/{filename}")
def serve_upload(filename: str):
    safe_name = Path(filename).name
    target = UPLOADS_DIR / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found")
    return FileResponse(target)


@app.get("/api/benchmark", response_class=JSONResponse)
def benchmark_summary():
    return get_ml_engine().metrics_summary()


@app.get("/api/email-logs", response_class=JSONResponse)
def list_email_logs(db: Session = Depends(get_db)):
    logs = db.query(EmailDispatchLog).order_by(desc(EmailDispatchLog.id)).limit(30).all()
    return [
        {
            "petition_id": l.petition_id,
            "department": l.department,
            "recipient_email": l.recipient_email,
            "subject": l.subject,
            "delivery_mode": l.delivery_mode,
            "status_detail": l.status_detail,
            "sent_at": l.sent_at.isoformat() if l.sent_at else None,
        }
        for l in logs
    ]


@app.get("/api/petitions/{petition_id}", response_class=JSONResponse)
def get_petition_json(petition_id: str, db: Session = Depends(get_db)):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")
    transcript = _ensure_transcript(petition, db)
    return {
        "triage": petition.to_schema_dict(),
        "status": petition.status,
        "raw_text": petition.raw_text,
        "english_transcript": transcript,
        "attachment": petition.attachment_filename,
        "email_info": _email_preview_dict(db, petition),
        "kpis": _compute_pending_kpis(db),
    }


@app.get("/api/petitions/{petition_id}/audio")
async def get_petition_audio(
    petition_id: str,
    mode: str = Query("transcript"),
    rate: float = Query(1.0),
    db: Session = Depends(get_db),
):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")

    clamped_rate = max(0.75, min(rate, 1.5))
    if mode == "original":
        spoken_text = petition.raw_text
        lang = petition.language_detected
    elif mode == "summary":
        spoken_text = petition.clerk_voice_over_script
        lang = "English"
    else:
        spoken_text = _ensure_transcript(petition, db)
        lang = "English"

    try:
        mp3_path = await synthesize_mp3(
            text=spoken_text,
            language=lang,
            cache_dir=AUDIO_DIR,
            rate=clamped_rate,
        )
        return FileResponse(mp3_path, media_type="audio/mpeg", filename=f"{petition_id}_{mode}.mp3")
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Audio synthesis failed: {exc}")


@app.post("/api/extract-file", response_class=JSONResponse)
async def extract_file_preview(file: UploadFile = File(...)):
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    temp_name, dest_path = _save_upload_file(file)
    dest_path.write_bytes(raw_bytes)
    extracted_text, method = extract_text_from_file(dest_path)
    return {
        "filename": temp_name,
        "original_name": file.filename or temp_name,
        "extracted_text": extracted_text,
        "method": method,
    }


@app.post("/api/triage", response_class=JSONResponse)
async def triage_endpoint(
    text: str = Form(""),
    file: UploadFile | None = File(None),
    uploaded_filename: str = Form(""),
    auto_email: bool = Form(True),
    override_email: str = Form(""),
    db: Session = Depends(get_db),
):
    saved_filename = uploaded_filename.strip() or None
    extraction_method = None
    extracted_from_file = ""

    if file and (file.filename or file.content_type):
        raw_bytes = await file.read()
        if raw_bytes:
            saved_filename, dest_path = _save_upload_file(file)
            dest_path.write_bytes(raw_bytes)
            extracted_from_file, extraction_method = extract_text_from_file(dest_path)
    elif saved_filename:
        existing_file = UPLOADS_DIR / Path(saved_filename).name
        if existing_file.exists() and not (text or "").strip():
            extracted_from_file, extraction_method = extract_text_from_file(existing_file)

    cleaned_text = (text or "").strip()
    if not cleaned_text and extracted_from_file:
        cleaned_text = extracted_from_file
    elif cleaned_text and extracted_from_file and extracted_from_file not in cleaned_text:
        cleaned_text = f"{cleaned_text}\n\n{extracted_from_file}"

    if not cleaned_text:
        raise HTTPException(
            status_code=400,
            detail="Please enter petition text or upload/paste a readable image, PDF, or TXT document.",
        )

    t_hash = _hash_text(cleaned_text)

    existing_exact = (
        db.query(Petition)
        .filter(Petition.text_hash == t_hash)
        .order_by(desc(Petition.id))
        .first()
    )
    if existing_exact:
        transcript = _ensure_transcript(existing_exact, db)
        return {
            "triage": existing_exact.to_schema_dict(),
            "status": existing_exact.status,
            "raw_text": existing_exact.raw_text,
            "english_transcript": transcript,
            "attachment": existing_exact.attachment_filename or saved_filename,
            "extracted_text": cleaned_text,
            "extraction_method": extraction_method,
            "duplicate_prevented": True,
            "duplicate_message": f"Identical content already stored as {existing_exact.petition_id}. No duplicate created.",
            "email_info": _email_preview_dict(db, existing_exact),
            "kpis": _compute_pending_kpis(db),
            "queue": _pending_queue(db),
            "meta": {
                "engine": "OpenAI (gpt-4o-mini)" if _load_env_key("OPENAI_API_KEY") else "ML + Multilingual Vector Engine",
                "matched_ids": [existing_exact.petition_id],
            },
        }

    existing = db.query(Petition).all()
    if existing:
        ml = get_ml_engine()
        scores = ml.similarity_scores(cleaned_text, [p.raw_text for p in existing])
        best_idx = max(range(len(scores)), key=lambda i: scores[i])
        if scores[best_idx] >= 0.96:
            match_row = existing[best_idx]
            transcript = _ensure_transcript(match_row, db)
            return {
                "triage": match_row.to_schema_dict(),
                "status": match_row.status,
                "raw_text": match_row.raw_text,
                "english_transcript": transcript,
                "attachment": match_row.attachment_filename or saved_filename,
                "extracted_text": cleaned_text,
                "extraction_method": extraction_method,
                "duplicate_prevented": True,
                "duplicate_message": f"Near-identical content already exists as {match_row.petition_id}. No duplicate created.",
                "email_info": _email_preview_dict(db, match_row),
                "kpis": _compute_pending_kpis(db),
                "queue": _pending_queue(db),
                "meta": {
                    "engine": "OpenAI (gpt-4o-mini)" if _load_env_key("OPENAI_API_KEY") else "ML + Multilingual Vector Engine",
                    "matched_ids": [match_row.petition_id],
                },
            }

    detected_lang = detect_language(cleaned_text)
    english_transcript = transcribe_to_english(cleaned_text, detected_lang)

    petition_id = _next_petition_id(db)
    result, meta = analyze_petition_with_meta(
        text=cleaned_text,
        petition_id=petition_id,
        existing_petitions=existing,
        english_transcript=english_transcript,
    )

    dept_email = (override_email or "").strip() or get_department_email(
        db, result.classification.sub_department
    )
    record = Petition(
        petition_id=petition_id,
        raw_text=cleaned_text,
        english_transcript=english_transcript,
        text_hash=t_hash,
        language_detected=result.language_detected,
        applicant_name=result.applicant_details.name,
        location=result.applicant_details.location,
        institution_or_office=result.applicant_details.institution_or_office,
        category=result.classification.category,
        scheme_name=result.classification.scheme_name,
        sub_department=result.classification.sub_department,
        is_repeated=result.grievance_status.is_repeated,
        repeat_count=result.grievance_status.repeat_count,
        summary=result.grievance_status.summary,
        priority_level=result.urgency_and_sla.priority_level,
        emergency_reason=result.urgency_and_sla.emergency_reason,
        sla_deadline_days=result.urgency_and_sla.sla_deadline_days,
        recommended_action=result.urgency_and_sla.recommended_action,
        clerk_voice_over_script=result.clerk_voice_over_script,
        status="Pending",
        attachment_filename=saved_filename,
        routed_email=dept_email,
        email_status="Not Dispatched",
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    if auto_email:
        email_info = dispatch_department_email(db, record, override_email=override_email)
    else:
        email_info = _email_preview_dict(db, record)

    return {
        "triage": result.model_dump(),
        "status": record.status,
        "raw_text": record.raw_text,
        "english_transcript": english_transcript,
        "attachment": saved_filename,
        "extracted_text": cleaned_text,
        "extraction_method": extraction_method,
        "duplicate_prevented": False,
        "email_info": email_info,
        "kpis": _compute_pending_kpis(db),
        "queue": _pending_queue(db),
        "meta": meta,
    }


@app.post("/api/petitions/{petition_id}/send-email", response_class=JSONResponse)
async def send_petition_email(
    petition_id: str,
    recipient_email: str = Form(""),
    db: Session = Depends(get_db),
):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")
    return dispatch_department_email(db, petition, override_email=recipient_email)


@app.post("/api/petitions/{petition_id}/process", response_class=JSONResponse)
async def process_petition(
    petition_id: str,
    sub_department: str = Form(None),
    active_clerk_id: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")

    clerk = _get_active_clerk(db, active_clerk_id)
    if sub_department:
        petition.sub_department = sub_department.strip()
        petition.routed_email = get_department_email(db, petition.sub_department)
    petition.status = "Processed"
    petition.processed_by_id = clerk.clerk_id
    petition.processed_by_name = clerk.full_name
    db.commit()

    return {
        "petition_id": petition.petition_id,
        "status": petition.status,
        "sub_department": petition.sub_department,
        "processed_by": clerk.full_name,
        "kpis": _compute_overall_kpis(db),
    }


@app.delete("/api/petitions/{petition_id}", response_class=JSONResponse)
@app.post("/api/petitions/{petition_id}/delete", response_class=JSONResponse)
async def delete_petition(petition_id: str, db: Session = Depends(get_db)):
    petition = db.query(Petition).filter(Petition.petition_id == petition_id).first()
    if not petition:
        raise HTTPException(status_code=404, detail="Petition not found")

    att = petition.attachment_filename
    db.delete(petition)
    db.commit()

    if att:
        still_used = db.query(Petition).filter(Petition.attachment_filename == att).count()
        if still_used == 0:
            target = UPLOADS_DIR / Path(att).name
            if target.exists() and target.is_file():
                target.unlink(missing_ok=True)

    return {
        "ok": True,
        "deleted_id": petition_id,
        "kpis": _compute_overall_kpis(db),
        "pending_kpis": _compute_pending_kpis(db),
    }


@app.post("/api/petitions/clear-duplicates", response_class=JSONResponse)
async def clear_duplicates_endpoint(db: Session = Depends(get_db)):
    removed = _deduplicate_db(db)
    return {"ok": True, "removed": removed, "kpis": _compute_overall_kpis(db)}


@app.post("/api/clerks/switch", response_class=JSONResponse)
async def switch_clerk(
    clerk_id: str = Form(...),
    db: Session = Depends(get_db),
):
    clerk = db.query(ClerkProfile).filter(ClerkProfile.clerk_id == clerk_id).first()
    if not clerk:
        raise HTTPException(status_code=404, detail="Clerk not found")
    resp = JSONResponse({"ok": True, "clerk_id": clerk.clerk_id, "full_name": clerk.full_name})
    resp.set_cookie(key="active_clerk_id", value=clerk.clerk_id, httponly=False, samesite="lax")
    return resp


@app.post("/api/clerks/update", response_class=JSONResponse)
async def update_clerk_profile(
    clerk_id: str = Form(...),
    full_name: str = Form(...),
    role_title: str = Form(...),
    department: str = Form(...),
    district: str = Form(...),
    languages: str = Form(...),
    email: str = Form(...),
    shift: str = Form(...),
    db: Session = Depends(get_db),
):
    clerk = db.query(ClerkProfile).filter(ClerkProfile.clerk_id == clerk_id).first()
    if not clerk:
        raise HTTPException(status_code=404, detail="Clerk not found")
    clerk.full_name = full_name.strip()
    clerk.role_title = role_title.strip()
    clerk.department = department.strip()
    clerk.district = district.strip()
    clerk.languages = languages.strip()
    clerk.email = email.strip()
    clerk.shift = shift.strip()
    db.commit()
    return {"ok": True}


@app.post("/api/settings/sla", response_class=JSONResponse)
async def update_sla_settings(
    critical_days: int = Form(3),
    high_days: int = Form(7),
    medium_days: int = Form(15),
    low_days: int = Form(30),
):
    SLA_CONFIG["CRITICAL"] = max(1, min(critical_days, 30))
    SLA_CONFIG["HIGH"] = max(1, min(high_days, 60))
    SLA_CONFIG["MEDIUM"] = max(1, min(medium_days, 90))
    SLA_CONFIG["LOW"] = max(1, min(low_days, 180))
    return {"ok": True, "sla_config": SLA_CONFIG}


@app.post("/api/settings/smtp", response_class=JSONResponse)
async def update_smtp_settings(
    smtp_host: str = Form(""),
    smtp_port: int = Form(587),
    smtp_user: str = Form(""),
    smtp_pass: str = Form(""),
    smtp_from: str = Form(""),
):
    cfg = save_smtp_config(smtp_host, smtp_port, smtp_user, smtp_pass, smtp_from)
    return {"ok": True, "configured": cfg["configured"]}


@app.post("/api/settings/department-routes", response_class=JSONResponse)
async def update_department_routes(
    routes_json: str = Form(...),
    db: Session = Depends(get_db),
):
    try:
        items = json.loads(routes_json)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    for dept_name, email in items.items():
        row = (
            db.query(DepartmentRoute)
            .filter(DepartmentRoute.department_name == dept_name)
            .first()
        )
        if row:
            row.email = str(email).strip()
        else:
            db.add(DepartmentRoute(department_name=dept_name, email=str(email).strip()))
    db.commit()
    return {"ok": True}


@app.post("/api/load-synthetic", response_class=JSONResponse)
async def load_synthetic_into_db(
    limit: int = Form(60),
    db: Session = Depends(get_db),
):
    dataset_path = DATA_DIR / "synthetic_petitions.json"
    if not dataset_path.exists():
        raise HTTPException(status_code=404, detail="Synthetic dataset not generated yet.")

    rows = json.loads(dataset_path.read_text(encoding="utf-8"))[: max(10, min(limit, 240))]
    existing_all = db.query(Petition).all()
    existing_hashes = {p.text_hash for p in existing_all if p.text_hash}
    added = 0

    for item in rows:
        t_hash = _hash_text(item["text"])
        if t_hash in existing_hashes:
            continue
        pid = _next_petition_id(db)
        result, _ = analyze_petition_with_meta(
            text=item["text"],
            petition_id=pid,
            existing_petitions=existing_all,
            english_transcript=item["english_transcript"],
        )
        is_proc = (added % 4 == 0)
        dept_email = get_department_email(db, result.classification.sub_department)
        record = Petition(
            petition_id=pid,
            raw_text=item["text"],
            english_transcript=item["english_transcript"],
            text_hash=t_hash,
            language_detected=result.language_detected,
            applicant_name=result.applicant_details.name or item.get("citizen_alias"),
            location=result.applicant_details.location or item.get("district"),
            institution_or_office=result.applicant_details.institution_or_office,
            category=result.classification.category,
            scheme_name=result.classification.scheme_name,
            sub_department=result.classification.sub_department,
            is_repeated=result.grievance_status.is_repeated,
            repeat_count=result.grievance_status.repeat_count,
            summary=result.grievance_status.summary,
            priority_level=result.urgency_and_sla.priority_level,
            emergency_reason=result.urgency_and_sla.emergency_reason,
            sla_deadline_days=result.urgency_and_sla.sla_deadline_days,
            recommended_action=result.urgency_and_sla.recommended_action,
            clerk_voice_over_script=result.clerk_voice_over_script,
            status="Processed" if is_proc else "Pending",
            processed_by_id="CLK-101" if is_proc else None,
            processed_by_name="Meenakshi Sundaram" if is_proc else None,
            routed_email=dept_email,
            email_status="Outbox Ready",
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        existing_all.append(record)
        existing_hashes.add(t_hash)
        added += 1

    return {"ok": True, "added": added, "kpis": _compute_overall_kpis(db)}


@app.post("/api/reset-demo", response_class=JSONResponse)
async def reset_demo_db(db: Session = Depends(get_db)):
    db.query(EmailDispatchLog).delete()
    db.query(Petition).delete()
    db.commit()
    _seed_initial_data(db)
    return {"ok": True, "kpis": _compute_overall_kpis(db)}
