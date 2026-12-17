from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
from typing import Iterable, Optional
import urllib.error
import urllib.request

from app.ml_engine import get_ml_engine
from app.models import Petition
from app.schemas import (
    ApplicantDetails,
    Classification,
    GrievanceStatus,
    TriageResult,
    UrgencyAndSLA,
)

BASE_DIR = Path(__file__).resolve().parent.parent

# Configurable internal triage targets (days)
SLA_CONFIG = {
    "CRITICAL": 3,
    "HIGH": 7,
    "MEDIUM": 15,
    "LOW": 30,
}

SCHEME_RULES = [
    {
        "category": "State Government",
        "scheme_name": "Naan Mudhalvan",
        "sub_department": "Higher Education & Skill Development Cell",
        "issue_gist": "pending skill training certification or higher education support",
        "keywords": [
            "naan mudhalvan",
            "mudhalvan",
            "நான் முதல்வன்",
            "நான்முதல்வன்",
            "skill training",
            "campus placement",
            "placement certificate",
            "திறன் பயிற்சி",
            "வளாகத் தேர்வு",
        ],
        "action": "Verify skill certification and pending support with the College Nodal Officer.",
    },
    {
        "category": "State Government",
        "scheme_name": "Pudhumai Penn",
        "sub_department": "Social Welfare & Higher Education Desk",
        "issue_gist": "delayed monthly educational stipend under Pudhumai Penn",
        "keywords": [
            "pudhumai penn",
            "pudhumaipenn",
            "புதுமைப் பெண்",
            "புதுமைப்பெண்",
            "girl student stipend",
            "moovalur",
        ],
        "action": "Verify bank seeding and college attendance with the District Social Welfare Nodal Desk.",
    },
    {
        "category": "State Government",
        "scheme_name": "Kalaignar Magalir Urimai Thogai",
        "sub_department": "Women Welfare & Revenue Desk",
        "issue_gist": "pending monthly women's entitlement disbursement",
        "keywords": [
            "magalir urimai",
            "kalaignar magalir",
            "மகளிர் உரிமை",
            "உரிமைத் தொகை",
        ],
        "action": "Check ration card eligibility and Aadhaar-NPCI mapping with the Tahsildar Welfare Desk.",
    },
    {
        "category": "Central Government",
        "scheme_name": "PM-KISAN",
        "sub_department": "Agriculture & Farmers Welfare Desk",
        "issue_gist": "blocked PM-KISAN farmer installment or e-KYC verification issue",
        "keywords": [
            "pm-kisan",
            "pm kisan",
            "kisan samman",
            "पीएम-किसान",
            "पीएम किसान",
            "किसान सम्मान",
            "கிசான்",
            "పీఎం కిసాన్",
            "రైతు",
        ],
        "action": "Verify land record, Aadhaar e-KYC, and bank DBT status on the PM-KISAN portal.",
    },
    {
        "category": "Central Government",
        "scheme_name": "Ayushman Bharat (PM-JAY)",
        "sub_department": "Public Health & Insurance Cell",
        "issue_gist": "Ayushman Bharat health card or cashless hospital authorization issue",
        "keywords": [
            "ayushman",
            "pm-jay",
            "pmjay",
            "आयुष्मान",
            "ఆయుష్మాన్",
            "health card",
            "cashless treatment",
        ],
        "action": "Verify beneficiary Golden Card status and empanelled hospital authorization immediately.",
    },
    {
        "category": "Central Government",
        "scheme_name": "PM Awas Yojana (PMAY)",
        "sub_department": "Rural & Urban Housing Cell",
        "issue_gist": "pending housing subsidy or geo-tag verification under PMAY",
        "keywords": [
            "pmay",
            "awas yojana",
            "pm awas",
            "आवास योजना",
            "ప్రధానమంత్రి ఆవాస్",
            "housing subsidy",
        ],
        "action": "Inspect geo-tagged housing verification stage and release pending installment.",
    },
    {
        "category": "Central Government",
        "scheme_name": "National Scholarship Portal (NSP)",
        "sub_department": "Central Scholarship & Minority/SC-ST Cell",
        "issue_gist": "pending scholarship verification or PFMS disbursement",
        "keywords": [
            "national scholarship",
            "nsp",
            "post-matric",
            "post matric",
            "छात्रवृत्ति",
            "ఉపకారవేతనం",
            "scholarship",
            "உதவித்தொகை",
        ],
        "action": "Check institute verification and PFMS payment status for pending scholarship.",
    },
    {
        "category": "Central Government",
        "scheme_name": "MGNREGA",
        "sub_department": "Rural Development & Panchayat Raj Desk",
        "issue_gist": "delayed MGNREGA wage payment or job card update",
        "keywords": [
            "mgnrega",
            "nrega",
            "100 days work",
            "मनरेगा",
            "100 நாள் வேலை",
            "ఉపాధి హామీ",
        ],
        "action": "Audit muster roll attendance and clear pending wage disbursal with Block Office.",
    },
    {
        "category": "General",
        "scheme_name": "Unknown",
        "sub_department": "Municipal Water & Public Health Desk",
        "issue_gist": "drinking water contamination or broken municipal pipeline causing illness",
        "keywords": [
            "drinking water",
            "sewage",
            "pipeline",
            "contamination",
            "குடிநீர்",
            "சாக்கடை",
            "पेयजल",
            "తాగునీరు",
            "మురుగునీరు",
            "fever",
            "జ్వరాలు",
        ],
        "action": "Dispatch municipal sanitation and water pipeline inspection team immediately.",
    },
    {
        "category": "General",
        "scheme_name": "Unknown",
        "sub_department": "Revenue & Land Records Desk",
        "issue_gist": "land patta transfer or survey record correction request",
        "keywords": [
            "patta",
            "chitta",
            "land survey",
            "பட்டா",
            "भूमि",
            "భూమి",
        ],
        "action": "Assign to Taluk Revenue Inspector for field verification and record update.",
    },
    {
        "category": "General",
        "scheme_name": "Unknown",
        "sub_department": "Public Grievance & RTI Cell",
        "issue_gist": "general administrative information or RTI inquiry",
        "keywords": [
            "rti",
            "information",
            "status",
            "inquiry",
            "enquiry",
            "தகவல் அறியும்",
        ],
        "action": "Provide written status response with reference tracking details.",
    },
]

DEPT_TO_CATEGORY = {
    "Higher Education & Skill Development Cell": ("State Government", "Naan Mudhalvan"),
    "Social Welfare & Higher Education Desk": ("State Government", "Pudhumai Penn"),
    "Agriculture & Farmers Welfare Desk": ("Central Government", "PM-KISAN"),
    "Public Health & Insurance Cell": ("Central Government", "Ayushman Bharat (PM-JAY)"),
    "Rural & Urban Housing Cell": ("Central Government", "PM Awas Yojana (PMAY)"),
    "Rural Development & Panchayat Raj Desk": ("Central Government", "MGNREGA"),
    "Municipal Water & Public Health Desk": ("General", "Unknown"),
    "Revenue & Land Records Desk": ("General", "Unknown"),
}

KNOWN_LOCATIONS = [
    ("Tiruvallur", "Tiruvallur District"),
    ("Thiruvallur", "Tiruvallur District"),
    ("திருவள்ளூர்", "Tiruvallur District"),
    ("Salem", "Salem District"),
    ("சேலம்", "Salem District"),
    ("Chennai", "Chennai"),
    ("சென்னை", "Chennai"),
    ("Madurai", "Madurai District"),
    ("மதுரை", "Madurai District"),
    ("Coimbatore", "Coimbatore District"),
    ("கோயம்புத்தூர்", "Coimbatore District"),
    ("Trichy", "Tiruchirappalli District"),
    ("Tirunelveli", "Tirunelveli District"),
    ("Vellore", "Vellore District"),
    ("Thanjavur", "Thanjavur District"),
    ("Erode", "Erode District"),
    ("Kanchipuram", "Kanchipuram District"),
    ("Varanasi", "Varanasi District"),
    ("वाराणसी", "Varanasi District"),
    ("Lucknow", "Lucknow District"),
    ("लखनऊ", "Lucknow District"),
    ("Patna", "Patna District"),
    ("Jaipur", "Jaipur District"),
    ("Vijayawada", "Vijayawada, Krishna District"),
    ("విజయవాడ", "Vijayawada, Krishna District"),
    ("Krishna", "Krishna District"),
    ("కృష్ణ", "Krishna District"),
    ("Hyderabad", "Hyderabad"),
    ("Guntur", "Guntur District"),
    ("Visakhapatnam", "Visakhapatnam District"),
]


def _load_env_key(key_name: str) -> Optional[str]:
    """Read an optional API key from process env or local .env file."""
    val = os.getenv(key_name)
    if val:
        return val.strip()
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith(f"{key_name}="):
                raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                if raw:
                    return raw
    return None


def detect_language(text: str) -> str:
    """Detect script among Tamil, Hindi (Devanagari), Telugu, or English."""
    tamil_chars = len(re.findall(r"[\u0B80-\u0BFF]", text))
    hindi_chars = len(re.findall(r"[\u0900-\u097F]", text))
    telugu_chars = len(re.findall(r"[\u0C00-\u0C7F]", text))

    counts = {
        "Tamil": tamil_chars,
        "Hindi": hindi_chars,
        "Telugu": telugu_chars,
    }
    best_lang = max(counts, key=counts.get)
    if counts[best_lang] >= 4:
        return best_lang
    return "English"


def extract_applicant_details(text: str) -> ApplicantDetails:
    """Extract sender name, location, and institution/office without inventing values."""
    name = None
    location = None
    institution = None

    name_patterns = [
        r"\bI\s+am\s+([A-Za-z0-9\.\-]+(?:\s+[A-Za-z0-9\.\-]+){0,2}?)(?:\s+from|\s+at|\s+residing|\s+in|,|\.)",
        r"\bMy\s+name\s+is\s+([A-Za-z0-9\.\-]+(?:\s+[A-Za-z0-9\.\-]+){0,2}?)(?:\s+from|\s+of|,|\.)",
        r"\bFrom\s*[:\-]\s*([A-Za-z0-9\.\-\s]{3,40}?)(?:,|\n|$)",
        r"\bName\s*[:\-]\s*([A-Za-z0-9\.\-\s]{3,40}?)(?:,|\n|$)",
        r"அனுப்புநர்\s*[:\-]\s*([^,\n]+)",
        r"मैं\s+([^,\n]+?)(?:,|\s+जिला|\s+जिले|\s+निवासी)",
        r"నేను\s+[^\n]*?\s+నుండి\s+([^\s,\.]+)",
    ]
    for pat in name_patterns:
        match = re.search(pat, text, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" .,-:")
            if 2 <= len(candidate) <= 60:
                name = candidate
                break

    for token, normalized in KNOWN_LOCATIONS:
        if token.lower() in text.lower():
            location = normalized
            break

    if not location:
        loc_match = re.search(
            r"\bfrom\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:district|taluk|city|village))\b",
            text,
            flags=re.IGNORECASE,
        )
        if loc_match:
            location = loc_match.group(1).strip()

    inst_patterns = [
        r"((?:Government|Govt\.?|District|State|Sri|St\.?)\s+[A-Za-z'\s]+(?:Engineering\s+College|Polytechnic\s+Institute|Degree\s+College|College|School|University|Hospital|Office))",
        r"([A-Za-z\s]+(?:Engineering\s+College|Medical\s+College|Arts\s+College|High\s+School|Higher\s+Secondary\s+School))",
        r"(அரசு\s+பொறியியல்\s+கல்லூரி[^,\n]*)",
        r"([^,\n]*(?:கல்லூரி|பள்ளி)[^,\n]*)",
    ]
    for pat in inst_patterns:
        match = re.search(pat, text, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" .,-:")
            if 4 <= len(candidate) <= 100:
                institution = candidate
                break

    return ApplicantDetails(
        name=name,
        location=location,
        institution_or_office=institution,
    )


def classify_petition(text: str, english_transcript: str = "") -> tuple[Classification, str, str]:
    """Classify petition via keyword rules backed by the trained ML classifier."""
    combined = f"{text} {english_transcript}".strip()
    lowered = combined.lower()
    best_rule = None
    best_hits = 0

    for rule in SCHEME_RULES:
        hits = sum(1 for kw in rule["keywords"] if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_rule = rule

    if best_rule and best_hits > 0:
        return (
            Classification(
                category=best_rule["category"],
                scheme_name=best_rule["scheme_name"],
                sub_department=best_rule["sub_department"],
            ),
            best_rule["action"],
            best_rule["issue_gist"],
        )

    # Fallback to ML classifier trained on the 240-petition synthetic dataset
    ml = get_ml_engine()
    pred_dept, dept_conf, _, _ = ml.predict_department_and_urgency(combined)
    if dept_conf >= 0.38 and pred_dept in DEPT_TO_CATEGORY:
        cat, scheme = DEPT_TO_CATEGORY[pred_dept]
        return (
            Classification(
                category=cat,
                scheme_name=scheme,
                sub_department=pred_dept,
            ),
            f"Verify petitioner records and route to {pred_dept} (ML confidence {int(dept_conf * 100)}%).",
            f"grievance routed to {pred_dept}",
        )

    return (
        Classification(
            category="General",
            scheme_name="Unknown",
            sub_department="General Grievance & Collectorate Desk",
        ),
        "Review petition details, assign the jurisdictional department, and notify applicant.",
        "administrative grievance requiring departmental review",
    )


def _normalize_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[\w\u0900-\u0CFF]+", text.lower()) if len(t) > 2}


def detect_repeat(
    text: str,
    english_transcript: str,
    applicant: ApplicantDetails,
    scheme_name: str,
    existing_petitions: Iterable[Petition],
) -> tuple[bool, int, list[str]]:
    """Detect duplicates/paraphrases using vector cosine similarity + metadata overlap."""
    existing_list = list(existing_petitions)
    new_tokens = _normalize_tokens(text)
    matched_ids: list[str] = []

    query_text = (english_transcript or text).strip()
    candidate_texts = [(p.english_transcript or p.raw_text).strip() for p in existing_list]
    ml = get_ml_engine()
    cos_scores = ml.similarity_scores(query_text, candidate_texts)

    self_repeat_cues = [
        "second time",
        "third time",
        "repeated",
        "again",
        "already submitted",
        "follow-up",
        "re-submission",
        "two times",
        "இரண்டு முறை",
        "மீண்டும்",
        "दोबारा",
        "फिर से",
        "మళ్ళీ",
    ]
    self_reported = any(cue in text.lower() for cue in self_repeat_cues)

    for prev, cos_sim in zip(existing_list, cos_scores):
        prev_tokens = _normalize_tokens(prev.raw_text)
        union = new_tokens | prev_tokens
        jaccard = len(new_tokens & prev_tokens) / len(union) if union else 0.0
        seq_ratio = SequenceMatcher(None, text.lower()[:400], prev.raw_text.lower()[:400]).ratio()

        same_person = (
            applicant.name
            and prev.applicant_name
            and applicant.name.lower() == prev.applicant_name.lower()
        )
        same_scheme = (
            scheme_name != "Unknown"
            and prev.scheme_name.lower() == scheme_name.lower()
        )
        same_location = (
            applicant.location
            and prev.location
            and applicant.location.lower() == prev.location.lower()
        )

        if (
            cos_sim >= 0.48
            or seq_ratio >= 0.55
            or jaccard >= 0.38
            or (same_person and same_scheme)
            or (same_person and same_location)
        ):
            matched_ids.append(prev.petition_id)

    if matched_ids:
        return True, len(matched_ids) + 1, matched_ids
    if self_reported:
        return True, 2, []
    return False, 0, []


def score_urgency(
    text: str,
    english_transcript: str,
    is_repeated: bool,
    repeat_count: int,
    scheme_name: str,
) -> tuple[str, str, int]:
    """Determine priority level and internal triage target based on SLA_CONFIG + ML."""
    combined = f"{text} {english_transcript}".strip()
    lowered = combined.lower()

    critical_cues = [
        "emergency",
        "danger",
        "threat",
        "hospital",
        "surgery",
        "sewage",
        "contamination",
        "fever",
        "illness",
        "next week",
        "tomorrow",
        "placement",
        "உடனடியாக",
        "வளாகத் தேர்வு",
        "ఆరోగ్యం",
        "జ్వరాలు",
        "మురుగునీరు",
        "तुरंत",
        "आपातकालीन",
    ]
    high_cues = [
        "pending",
        "month",
        "months",
        "scholarship",
        "stipend",
        "delay",
        "blocked",
        "sowing",
        "financial",
        "exam",
        "நிலுவையில்",
        "உதவித்தொகை",
        "रुकी हुई",
        "किस्त",
    ]
    low_cues = ["rti", "information", "enquiry", "inquiry", "how to apply", "eligibility", "checklist"]

    has_critical = any(c in lowered for c in critical_cues)
    has_high = any(c in lowered for c in high_cues)
    has_low = any(c in lowered for c in low_cues)

    if has_critical or repeat_count >= 3:
        reasons = []
        if repeat_count >= 3:
            reasons.append(f"Repeated {repeat_count} times")
        if "sewage" in lowered or "fever" in lowered or "contamination" in lowered or "జ్వరాలు" in lowered:
            reasons.append("Immediate public health and sanitation hazard")
        elif "surgery" in lowered or "hospital" in lowered or "आपातकालीन" in lowered:
            reasons.append("Urgent medical or hospital authorization emergency")
        elif "placement" in lowered or "வளாகத் தேர்வு" in lowered or "next week" in lowered:
            reasons.append("Imminent academic or placement deadline next week")
        else:
            reasons.append("Urgent time-sensitive hardship reported in petition")
        return "CRITICAL", "; ".join(reasons), SLA_CONFIG["CRITICAL"]

    if has_high or is_repeated:
        if is_repeated:
            reason = f"Repeated complaint (#{repeat_count}) with ongoing service or financial delay"
            return "HIGH", reason, SLA_CONFIG["HIGH"]
        return "HIGH", f"Time-sensitive financial or academic impact under {scheme_name}", SLA_CONFIG["HIGH"]

    if has_low:
        return "LOW", "General information or eligibility inquiry", SLA_CONFIG["LOW"]

    # Consult trained ML urgency classifier when cues are neutral
    ml = get_ml_engine()
    _, _, pred_urg, urg_conf = ml.predict_department_and_urgency(combined)
    if urg_conf >= 0.45:
        return (
            pred_urg,
            f"ML urgency classification ({int(urg_conf * 100)}% confidence)",
            SLA_CONFIG.get(pred_urg, 15),
        )

    return "MEDIUM", "Standard administrative review requested", SLA_CONFIG["MEDIUM"]


def build_summary(
    text: str,
    language: str,
    classification: Classification,
    applicant: ApplicantDetails,
    issue_gist: str,
    is_repeated: bool,
) -> str:
    """Create a concise 1-2 line English summary suitable for all clerks."""
    loc_note = f" from {applicant.location}" if applicant.location else ""
    scheme_part = (
        f"under {classification.scheme_name}"
        if classification.scheme_name != "Unknown"
        else f"for {classification.sub_department}"
    )
    repeat_note = " (repeated grievance)" if is_repeated else ""

    if language == "English":
        clean_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        snippet = " ".join(clean_lines)
        if len(snippet) > 130:
            snippet = snippet[:127].rstrip() + "..."
        return f"Grievance{loc_note} {scheme_part}{repeat_note}: {snippet}"

    return (
        f"{language} petition{loc_note} {scheme_part}{repeat_note} "
        f"reporting {issue_gist}."
    )


def build_voice_script(
    language: str,
    applicant: ApplicantDetails,
    classification: Classification,
    issue_gist: str,
    is_repeated: bool,
    repeat_count: int,
    priority: str,
    reason: str,
    action: str,
    sla_days: int,
) -> str:
    """Generate a natural, <60-second A-to-Z spoken summary for TTS playback."""
    sender = applicant.name or "an unnamed applicant"
    loc = f"from {applicant.location}" if applicant.location else "with location unspecified"
    inst = f"at {applicant.institution_or_office}" if applicant.institution_or_office else ""
    scheme_desc = (
        f"the {classification.category} {classification.scheme_name} scheme"
        if classification.scheme_name != "Unknown"
        else f"the {classification.sub_department}"
    )

    if is_repeated:
        repeat_clause = f"Alert: this is a repeated complaint raised {repeat_count} times."
    else:
        repeat_clause = "This is a new complaint with no prior duplicate match."

    return (
        f"Clerk briefing. Petition in {language} from {sender} {loc} {inst}, "
        f"regarding {issue_gist} under {scheme_desc}. {repeat_clause} "
        f"Priority is {priority} because: {reason}. "
        f"Action required: {action} "
        f"Route to the {classification.sub_department}. Target resolution deadline is {sla_days} days."
    ).replace("  ", " ")


def _try_openai_triage(
    text: str,
    petition_id: str,
    existing_petitions: Iterable[Petition],
) -> Optional[TriageResult]:
    """Optional live LLM upgrade when OPENAI_API_KEY is configured in .env."""
    api_key = _load_env_key("OPENAI_API_KEY")
    if not api_key:
        return None

    history_snippets = [
        f"- {p.petition_id} | {p.applicant_name} | {p.location} | {p.scheme_name}: {p.summary}"
        for p in list(existing_petitions)[-10:]
    ]
    history_block = "\n".join(history_snippets) or "None"

    system_prompt = (
        "You are an AI Government Grievance & Petition Triage Assistant. "
        "Respond ONLY with valid JSON matching keys: petition_id, language_detected "
        "(English|Tamil|Hindi|Telugu), applicant_details {name, location, institution_or_office}, "
        "classification {category (Central Government|State Government|General), scheme_name, sub_department}, "
        "grievance_status {is_repeated, repeat_count, summary}, "
        "urgency_and_sla {priority_level (CRITICAL|HIGH|MEDIUM|LOW), emergency_reason, sla_deadline_days, recommended_action}, "
        "clerk_voice_over_script (<60s spoken English summary). Never invent missing details; use null."
    )
    user_prompt = (
        f"Petition ID: {petition_id}\n"
        f"Previous records:\n{history_block}\n\n"
        f"Incoming petition:\n{text}"
    )

    body = json.dumps(
        {
            "model": "gpt-4o-mini",
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            parsed = json.loads(payload["choices"][0]["message"]["content"])
            parsed["petition_id"] = petition_id
            return TriageResult.model_validate(parsed)
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError):
        return None


def analyze_petition_with_meta(
    text: str,
    petition_id: str,
    existing_petitions: Iterable[Petition],
    english_transcript: str = "",
) -> tuple[TriageResult, dict]:
    """Run LLM triage if configured, otherwise ML + multilingual rule engine."""
    existing_list = list(existing_petitions)
    language = detect_language(text)
    applicant = extract_applicant_details(text)
    classification, action, issue_gist = classify_petition(text, english_transcript)
    is_repeated, repeat_count, matched_ids = detect_repeat(
        text, english_transcript, applicant, classification.scheme_name, existing_list
    )

    llm_result = _try_openai_triage(text, petition_id, existing_list)
    if llm_result is not None:
        return llm_result, {"engine": "OpenAI (gpt-4o-mini)", "matched_ids": matched_ids}

    priority, reason, sla_days = score_urgency(
        text, english_transcript, is_repeated, repeat_count, classification.scheme_name
    )
    summary = build_summary(
        text, language, classification, applicant, issue_gist, is_repeated
    )
    voice_script = build_voice_script(
        language=language,
        applicant=applicant,
        classification=classification,
        issue_gist=issue_gist,
        is_repeated=is_repeated,
        repeat_count=repeat_count,
        priority=priority,
        reason=reason,
        action=action,
        sla_days=sla_days,
    )

    result = TriageResult(
        petition_id=petition_id,
        language_detected=language,
        applicant_details=applicant,
        classification=classification,
        grievance_status=GrievanceStatus(
            is_repeated=is_repeated,
            repeat_count=repeat_count,
            summary=summary,
        ),
        urgency_and_sla=UrgencyAndSLA(
            priority_level=priority,
            emergency_reason=reason,
            sla_deadline_days=sla_days,
            recommended_action=action,
        ),
        clerk_voice_over_script=voice_script,
    )
    return result, {"engine": "ML + Multilingual Vector Engine", "matched_ids": matched_ids}


def analyze_petition(
    text: str,
    petition_id: str,
    existing_petitions: Iterable[Petition],
) -> TriageResult:
    result, _ = analyze_petition_with_meta(text, petition_id, existing_petitions)
    return result
