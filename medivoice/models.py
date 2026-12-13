"""ORM models implementing the PRD §9 data model. PHI columns are encrypted at rest."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .crypto import decrypt_text, encrypt_text
from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class EncryptedText(TypeDecorator):
    """Transparently Fernet-encrypts text values before they hit the database."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_text(value)

    def process_result_value(self, value, dialect):
        return decrypt_text(value)


class EncryptedJSON(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        import json

        return None if value is None else encrypt_text(json.dumps(value, ensure_ascii=False))

    def process_result_value(self, value, dialect):
        import json

        return None if value is None else json.loads(decrypt_text(value))


class IntakeSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    patient_ref: Mapped[str | None] = mapped_column(String(64))  # pseudonymous reference (e.g. MRN alias)
    patient_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # The clinic the patient chose. Only this clinic's staff can see or respond to the record.
    clinic_id: Mapped[str | None] = mapped_column(ForeignKey("clinics.id", ondelete="RESTRICT"), index=True)
    consent_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|granted|declined|withdrawn
    consent_version: Mapped[str | None] = mapped_column(String(32))
    consent_audio_retention: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    language: Mapped[str] = mapped_column(String(16), default="en")
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|review|completed|escalated
    stage: Mapped[str] = mapped_column(String(16), default="consent")  # consent|intake|review|done
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    retention_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="TranscriptSegment.seq"
    )
    fields: Mapped[list[IntakeField]] = relationship(back_populates="session", cascade="all, delete-orphan")
    safety_events: Mapped[list[SafetyEvent]] = relationship(back_populates="session", cascade="all, delete-orphan")
    summaries: Mapped[list[Summary]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="Summary.version"
    )
    feedback: Mapped[list[Feedback]] = relationship(cascade="all, delete-orphan")
    callbacks: Mapped[list[CallbackRequest]] = relationship(cascade="all, delete-orphan")
    responses: Mapped[list[ClinicResponse]] = relationship(cascade="all, delete-orphan",
                                                           order_by="ClinicResponse.created_at")
    clinic: Mapped[Clinic | None] = relationship()
    patient: Mapped[User | None] = relationship(foreign_keys=[patient_user_id])


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(16))  # patient|assistant
    source: Mapped[str] = mapped_column(String(16), default="text")  # voice|text|system
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    original_text: Mapped[str] = mapped_column(EncryptedText)
    normalized_text: Mapped[str | None] = mapped_column(EncryptedText)
    language: Mapped[str | None] = mapped_column(String(16))
    asr_confidence: Mapped[float | None] = mapped_column(Float)
    audio_ref: Mapped[str | None] = mapped_column(String(256))
    citations: Mapped[list | None] = mapped_column(JSON)  # education answers: source references
    meta: Mapped[dict | None] = mapped_column(JSON)  # model/prompt/ruleset/index versions, intent
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[IntakeSession] = relationship(back_populates="segments")


class IntakeField(Base):
    __tablename__ = "intake_fields"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(32))
    value: Mapped[str | None] = mapped_column(EncryptedText)
    status: Mapped[str] = mapped_column(String(16), default="captured")  # captured|unknown|declined|negated|removed
    patient_reported: Mapped[bool] = mapped_column(Boolean, default=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    transcript_span_ids: Mapped[list] = mapped_column(JSON, default=list)  # [{segment_id,start,end}]
    evidence: Mapped[str | None] = mapped_column(EncryptedText)  # exact quoted text from transcript
    extractor: Mapped[str] = mapped_column(String(32), default="rules")  # rules|llm|patient_correction|clinician
    confirmed_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_by_clinician: Mapped[bool] = mapped_column(Boolean, default=False)
    history: Mapped[list] = mapped_column(EncryptedJSON, default=list)  # correction trail
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    session: Mapped[IntakeSession] = relationship(back_populates="fields")


class SafetyEvent(Base):
    __tablename__ = "safety_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[str | None] = mapped_column(String(32))
    rule_id: Mapped[str] = mapped_column(String(64))
    rule_version: Mapped[str] = mapped_column(String(32))
    matched_indicators: Mapped[list] = mapped_column(EncryptedJSON, default=list)
    severity: Mapped[str] = mapped_column(String(16))  # critical|high
    negated: Mapped[bool] = mapped_column(Boolean, default=False)
    user_facing_action: Mapped[str] = mapped_column(String(32))  # emergency|crisis|urgent|confirm
    escalation_outcome: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[IntakeSession] = relationship(back_populates="safety_events")


class KnowledgeSource(Base):
    __tablename__ = "knowledge_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # source_id
    title: Mapped[str] = mapped_column(String(256))
    publisher: Mapped[str] = mapped_column(String(256))
    url: Mapped[str | None] = mapped_column(String(512))
    review_date: Mapped[str | None] = mapped_column(String(32))
    jurisdiction: Mapped[str | None] = mapped_column(String(64))
    license: Mapped[str | None] = mapped_column(String(128))
    language: Mapped[str] = mapped_column(String(16), default="en")
    approval_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|approved|revoked
    approved_by: Mapped[str | None] = mapped_column(String(128))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(512))


class Summary(Base):
    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(EncryptedJSON)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    author: Mapped[str] = mapped_column(String(128), default="ai")  # 'ai' or clinician name
    versions: Mapped[dict] = mapped_column(JSON, default=dict)  # model/prompt/ruleset/index versions
    review_status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|edited|accepted|rejected
    reviewer: Mapped[str | None] = mapped_column(String(128))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clinical_assessment: Mapped[str | None] = mapped_column(EncryptedText)  # written only by clinicians
    change_note: Mapped[str | None] = mapped_column(Text)

    session: Mapped[IntakeSession] = relationship(back_populates="summaries")


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    reporter_role: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(32))  # transcription|extraction|answer|safety|other
    message: Mapped[str] = mapped_column(EncryptedText)
    target_id: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CallbackRequest(Base):
    __tablename__ = "callback_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="callback")  # callback|appointment
    preferred_time: Mapped[str | None] = mapped_column(String(128))
    contact: Mapped[str | None] = mapped_column(EncryptedText)
    status: Mapped[str] = mapped_column(String(16), default="requested")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    """Operational audit log. Never stores PHI — only identifiers and action metadata."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    clinic_id: Mapped[str | None] = mapped_column(String(32), index=True)  # tenant scope for clinic audit views
    actor: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str | None] = mapped_column(String(32))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSON)


class Clinic(Base):
    """A registered clinic (tenant). Patients can only choose clinics a platform admin has approved."""

    __tablename__ = "clinics"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    city: Mapped[str] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    languages: Mapped[list] = mapped_column(JSON, default=lambda: ["en", "ur", "ur-Latn"])
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|approved|suspended|rejected
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # retention_days, …
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(String(32))
    review_note: Mapped[str | None] = mapped_column(String(500))


class User(Base):
    """Account for every human user. Email is the login identifier; names/phones are encrypted PII."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(EncryptedText)
    phone: Mapped[str | None] = mapped_column(EncryptedText)
    role: Mapped[str] = mapped_column(String(24), index=True)
    clinic_id: Mapped[str | None] = mapped_column(ForeignKey("clinics.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|disabled
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(32))

    clinic: Mapped[Clinic | None] = relationship()


class AuthSession(Base):
    """Server-side login session. Only the SHA-256 of the bearer/cookie token is stored."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class ClinicResponse(Base):
    """A message from the selected clinic back to the patient about one intake record."""

    __tablename__ = "clinic_responses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    clinic_id: Mapped[str] = mapped_column(ForeignKey("clinics.id", ondelete="RESTRICT"), index=True)
    author_user_id: Mapped[str] = mapped_column(String(32))
    author_name: Mapped[str] = mapped_column(EncryptedText)
    kind: Mapped[str] = mapped_column(String(24), default="message")  # message|appointment|visit_advised
    message: Mapped[str] = mapped_column(EncryptedText)
    appointment_at: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_by_patient_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC so comparisons with utcnow() are safe."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
