from typing import Literal, Optional
from pydantic import BaseModel


class ApplicantDetails(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    institution_or_office: Optional[str] = None


class Classification(BaseModel):
    category: Literal["Central Government", "State Government", "General"]
    scheme_name: str
    sub_department: str


class GrievanceStatus(BaseModel):
    is_repeated: bool
    repeat_count: int
    summary: str


class UrgencyAndSLA(BaseModel):
    priority_level: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    emergency_reason: str
    sla_deadline_days: int
    recommended_action: str


class TriageResult(BaseModel):
    petition_id: Optional[str] = None
    language_detected: Literal["English", "Tamil", "Hindi", "Telugu"]
    applicant_details: ApplicantDetails
    classification: Classification
    grievance_status: GrievanceStatus
    urgency_and_sla: UrgencyAndSLA
    clerk_voice_over_script: str
