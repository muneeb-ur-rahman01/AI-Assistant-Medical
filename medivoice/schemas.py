"""Request bodies for the API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Lang = Literal["en", "ur", "ur-Latn"]


Email = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Name = Field(min_length=2, max_length=120)
Phone = Field(default=None, max_length=40, pattern=r"^[0-9+()\-\s]{6,40}$")


class RegisterPatientIn(BaseModel):
    full_name: str = Name
    email: str = Email
    password: str = Field(min_length=1, max_length=128)
    phone: str | None = Phone
    preferred_language: Lang = "en"
    accept_terms: bool


class ClinicIn(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    city: str = Field(min_length=2, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Phone
    email: str | None = Field(default=None, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    description: str | None = Field(default=None, max_length=1000)
    languages: list[Lang] = Field(default_factory=lambda: ["en", "ur", "ur-Latn"], min_length=1)


class ClinicAdminIn(BaseModel):
    full_name: str = Name
    email: str = Email
    password: str = Field(min_length=1, max_length=128)
    phone: str | None = Phone


class RegisterClinicIn(BaseModel):
    clinic: ClinicIn
    admin: ClinicAdminIn
    accept_terms: bool


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    mode: Literal["cookie", "bearer"] = "cookie"


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class StaffCreateIn(BaseModel):
    full_name: str = Name
    email: str = Email
    role: Literal["clinician", "clinic_admin"] = "clinician"
    temporary_password: str = Field(min_length=1, max_length=128)


class UserStatusIn(BaseModel):
    status: Literal["active", "disabled"]


class ClinicDecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ClinicResponseIn(BaseModel):
    kind: Literal["message", "appointment", "visit_advised"] = "message"
    message: str = Field(min_length=1, max_length=3000)
    appointment_at: str | None = Field(default=None, max_length=64)


class CallbackStatusIn(BaseModel):
    status: Literal["requested", "scheduled", "completed", "cancelled"]


class CreateSessionIn(BaseModel):
    clinic_id: str = Field(min_length=1, max_length=32)
    language: Lang = "en"


class ConsentIn(BaseModel):
    granted: bool
    audio_retention: bool = False
    consent_version: str


class TextTurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class RtcOfferIn(BaseModel):
    sdp: str = Field(min_length=10, max_length=20000)
    type: Literal["offer"] = "offer"


class FieldActionIn(BaseModel):
    action: Literal["confirm", "correct", "remove"]
    value: str | None = Field(default=None, max_length=300)


class AddFieldIn(BaseModel):
    field_name: Literal["chief_complaint", "onset", "duration", "severity", "medications", "allergies", "history",
                        "patient_goal", "symptoms"]
    value: str = Field(min_length=1, max_length=300)


class SafetyOutcomeIn(BaseModel):
    outcome: Literal["contacting_emergency_services", "going_to_emergency_department", "will_contact_clinic",
                     "not_an_emergency_continue", "declined"]


class FeedbackIn(BaseModel):
    category: Literal["transcription", "extraction", "answer", "safety", "summary", "other"]
    message: str = Field(min_length=1, max_length=2000)
    target_id: str | None = None


class CallbackIn(BaseModel):
    kind: Literal["callback", "appointment"] = "callback"
    preferred_time: str | None = Field(default=None, max_length=128)
    contact: str | None = Field(default=None, max_length=128)


class ClinicianFieldEditIn(BaseModel):
    value: str | None = Field(default=None, max_length=300)
    status: Literal["captured", "unknown", "removed"] = "captured"
    note: str | None = Field(default=None, max_length=500)


class SummaryEditIn(BaseModel):
    narrative: str | None = Field(default=None, max_length=5000)
    clinician_notes: str | None = Field(default=None, max_length=5000)
    change_note: str = Field(min_length=1, max_length=500)
    regenerate_from_fields: bool = False


class SummaryReviewIn(BaseModel):
    decision: Literal["accept", "reject"]
    clinical_assessment: str | None = Field(default=None, max_length=5000)
    reason: str | None = Field(default=None, max_length=500)


class ClinicProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=160)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Phone
    email: str | None = Field(default=None, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    description: str | None = Field(default=None, max_length=1000)
    languages: list[Lang] | None = Field(default=None, min_length=1)
    retention_days: int | None = Field(default=None, ge=1, le=3650)


class SafetyEvalIn(BaseModel):
    texts: list[str] | None = None
