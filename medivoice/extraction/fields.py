"""Intake field catalogue and multilingual labels."""
from __future__ import annotations

# Order in which the follow-up policy asks for missing information (PRD §3, FR-04).
REQUIRED_FIELDS = [
    "chief_complaint",
    "onset",
    "duration",
    "severity",
    "medications",
    "allergies",
    "history",
    "patient_goal",
]
MULTI_VALUED = {"symptoms", "denied_symptoms", "medications", "allergies", "history"}
ALL_FIELDS = REQUIRED_FIELDS + ["symptoms", "denied_symptoms"]

LABELS = {
    "en": {
        "chief_complaint": "main concern", "onset": "started", "duration": "duration", "severity": "severity",
        "medications": "medicines", "allergies": "allergies", "history": "health conditions",
        "patient_goal": "what you would like help with", "symptoms": "symptoms", "denied_symptoms": "not present",
    },
    "ur-Latn": {
        "chief_complaint": "aham masla", "onset": "shuru hua", "duration": "arsa", "severity": "shiddat",
        "medications": "dawaiyan", "allergies": "allergy", "history": "purani bimariyan",
        "patient_goal": "aap ki zaroorat", "symptoms": "alamaat", "denied_symptoms": "mojood nahi",
    },
    "ur": {
        "chief_complaint": "بنیادی مسئلہ", "onset": "شروعات", "duration": "دورانیہ", "severity": "شدت",
        "medications": "دوائیں", "allergies": "الرجی", "history": "پرانی بیماریاں",
        "patient_goal": "آپ کی ضرورت", "symptoms": "علامات", "denied_symptoms": "موجود نہیں",
    },
}
