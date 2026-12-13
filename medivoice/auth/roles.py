"""Role catalogue (PRD §4) and what each role may do.

Tenant roles are bound to exactly one clinic. Platform roles are never given access to patient records
(least privilege): they operate clinics, safety content and audit, not clinical data.
"""
from __future__ import annotations

PATIENT = "patient"
CLINICIAN = "clinician"
CLINIC_ADMIN = "clinic_admin"
PLATFORM_ADMIN = "platform_admin"
SAFETY_REVIEWER = "safety_reviewer"
AUDITOR = "auditor"

CLINIC_ROLES = {CLINICIAN, CLINIC_ADMIN}
PLATFORM_ROLES = {PLATFORM_ADMIN, SAFETY_REVIEWER, AUDITOR}
ALL_ROLES = {PATIENT} | CLINIC_ROLES | PLATFORM_ROLES

LABELS = {
    PATIENT: "Patient",
    CLINICIAN: "Clinician",
    CLINIC_ADMIN: "Clinic administrator",
    PLATFORM_ADMIN: "Platform administrator",
    SAFETY_REVIEWER: "Clinical safety reviewer",
    AUDITOR: "Auditor",
}

# Permission matrix — the single source of truth used by the API and exposed to the UI (for navigation only;
# the server always re-checks).
PERMISSIONS = {
    PATIENT: {"consult.create", "record.own.read", "record.own.write"},
    CLINICIAN: {"clinic.records.read", "clinic.records.review", "clinic.records.respond", "clinic.overview"},
    CLINIC_ADMIN: {"clinic.records.read", "clinic.records.respond", "clinic.overview", "clinic.staff.manage",
                   "clinic.settings.manage", "clinic.audit.read"},
    PLATFORM_ADMIN: {"platform.clinics.manage", "platform.users.manage", "platform.audit.read",
                     "platform.metrics.read", "platform.retention.run", "platform.overview"},
    SAFETY_REVIEWER: {"safety.rules.read", "safety.suite.run", "knowledge.manage", "feedback.read"},
    AUDITOR: {"platform.audit.read", "platform.metrics.read"},
}


def permissions(role: str) -> set[str]:
    return PERMISSIONS.get(role, set())
