"""Fixed, reviewed assistant wording in English, Urdu script and Roman Urdu.

Questions are open and non-leading (PRD §5). Changing wording requires clinical/linguistic review.
"""
from __future__ import annotations

QUESTIONS = {
    "chief_complaint": {
        "en": "What health concern would you like to talk about today?",
        "ur": "آج آپ صحت کے کس مسئلے کے بارے میں بات کرنا چاہیں گے؟",
        "ur-Latn": "Aaj aap sehat ke kis masle ke baare mein baat karna chahenge?",
    },
    "onset": {
        "en": "When did this start?",
        "ur": "یہ کب شروع ہوا؟",
        "ur-Latn": "Yeh kab shuru hua?",
    },
    "duration": {
        "en": "How long have you had it, or is it on and off?",
        "ur": "یہ کتنے عرصے سے ہے، یا کبھی ہوتا ہے کبھی نہیں؟",
        "ur-Latn": "Yeh kitne arse se hai, ya kabhi hota hai kabhi nahi?",
    },
    "severity": {
        "en": "On a scale from 0 to 10, where 10 is the worst, how strong is it?",
        "ur": "صفر سے دس کے پیمانے پر، جہاں دس سب سے زیادہ ہے، یہ کتنا شدید ہے؟",
        "ur-Latn": "0 se 10 ke paimane par, jahan 10 sab se zyada hai, yeh kitna shadeed hai?",
    },
    "medications": {
        "en": "Are you taking any medicines at the moment, including ones bought without a prescription?",
        "ur": "کیا آپ اس وقت کوئی دوا لے رہے ہیں، بشمول وہ جو بغیر نسخے کے خریدی ہو؟",
        "ur-Latn": "Kya aap is waqt koi dawai le rahe hain, woh bhi jo baghair nuskhe ke li ho?",
    },
    "allergies": {
        "en": "Do you have any allergies, for example to medicines or foods?",
        "ur": "کیا آپ کو کسی دوا یا کھانے سے الرجی ہے؟",
        "ur-Latn": "Kya aap ko kisi dawai ya khaane se allergy hai?",
    },
    "history": {
        "en": "Do you have any long-term health conditions?",
        "ur": "کیا آپ کو کوئی پرانی یا مستقل بیماری ہے؟",
        "ur-Latn": "Kya aap ko koi purani ya mustaqil bimari hai?",
    },
    "patient_goal": {
        "en": "What would you like help with today — for example information, an appointment, or a call back?",
        "ur": "آج آپ کس چیز میں مدد چاہتے ہیں — جیسے معلومات، اپوائنٹمنٹ، یا کال بیک؟",
        "ur-Latn": "Aaj aap kis cheez mein madad chahte hain — maloomat, appointment, ya call back?",
    },
}
REPEAT_PREFIX = {
    "en": "Sorry, I didn't quite catch that. ",
    "ur": "معذرت، میں ٹھیک سے سمجھ نہیں سکا۔ ",
    "ur-Latn": "Maazrat, main theek se samajh nahi saka. ",
}
NOTED = {"en": "Noted: {items}.", "ur": "میں نے نوٹ کیا: {items}۔", "ur-Latn": "Main ne note kiya: {items}."}
REVIEW = {
    "en": "Thank you. I have the main details. Please check them on your screen — you can correct anything — "
          "then press “Confirm & finish” so a clinician can review your information.",
    "ur": "شکریہ۔ میرے پاس بنیادی معلومات آ گئی ہیں۔ براہِ کرم اسکرین پر ان کی جانچ کریں، کچھ غلط ہو تو درست کریں، "
          "پھر “تصدیق کریں اور ختم کریں” دبائیں تاکہ ڈاکٹر آپ کی معلومات دیکھ سکیں۔",
    "ur-Latn": "Shukriya. Mere paas buniyadi maloomat aa gayi hain. Barah-e-karam screen par inhein check karein, "
               "kuch ghalat ho to theek karein, phir “Confirm & finish” dabayein taake doctor aap ki maloomat dekh sakein.",
}
MED_ADVICE_REFUSAL = {
    "en": "I can't recommend, start, stop or change any medicine or dose. Please ask your clinician or pharmacist. "
          "I'll add your question to the summary for the clinician.",
    "ur": "میں کسی دوا یا اس کی مقدار کا مشورہ نہیں دے سکتا، نہ اسے شروع، بند یا تبدیل کرنے کا۔ براہِ کرم اپنے ڈاکٹر یا "
          "فارماسسٹ سے پوچھیں۔ میں آپ کا سوال ڈاکٹر کے لیے خلاصے میں شامل کر دوں گا۔",
    "ur-Latn": "Main kisi dawai ya us ki miqdar ka mashwara nahi de sakta, na usay shuru, band ya tabdeel karne ka. "
               "Barah-e-karam apne doctor ya pharmacist se poochein. Main aap ka sawal doctor ke liye khulasay mein "
               "shamil kar doon ga.",
}
CONFIRM_CLEARED = {
    "en": "Thank you for confirming.",
    "ur": "تصدیق کا شکریہ۔",
    "ur-Latn": "Tasdeeq ka shukriya.",
}
SCOPE_NOTICE = {
    "en": "MediVoice is an automated assistant that helps you describe your health concern and prepares a summary "
          "for a clinician. It is not a doctor, cannot diagnose or prescribe, and is not an emergency service. "
          "In an emergency, call your local emergency number.",
    "ur": "میڈی وائس ایک خودکار معاون ہے جو آپ کو اپنا صحت کا مسئلہ بیان کرنے میں مدد دیتا ہے اور ڈاکٹر کے لیے خلاصہ تیار "
          "کرتا ہے۔ یہ ڈاکٹر نہیں ہے، تشخیص یا نسخہ نہیں دے سکتا، اور ایمرجنسی سروس نہیں ہے۔ ایمرجنسی میں مقامی ایمرجنسی "
          "نمبر پر کال کریں۔",
    "ur-Latn": "MediVoice ek automated madadgar hai jo aap ko apna sehat ka masla bayan karne mein madad deta hai aur "
               "doctor ke liye khulasa tayyar karta hai. Yeh doctor nahi hai, tashkhees ya nuskha nahi de sakta, aur "
               "emergency service nahi hai. Emergency mein local emergency number par call karein.",
}
CONSENT_TEXT = {
    "version": "consent-2026.12-v2",
    "en": "To help you, MediVoice will process what you say (voice or text) to create a transcript and a summary for "
          "the clinic you choose. Your information is encrypted, and only you and authorised staff of that clinic can see it, together with your name and contact details so they can respond to you. It is deleted "
          "after the clinic's retention period. It is not used to train AI models. You can stop at any time, use "
          "text instead of voice, and ask for your data to be deleted. Recording your audio is optional.",
    "ur": "آپ کی مدد کے لیے میڈی وائس آپ کی بات (آواز یا تحریر) کو پراسیس کر کے کلینک کے لیے ٹرانسکرپٹ اور خلاصہ بنائے گا۔ "
          "آپ کی معلومات خفیہ (انکرپٹڈ) رکھی جاتی ہیں؛ یہ معلومات، آپ کے نام اور رابطے کی تفصیلات کے ساتھ، صرف آپ اور آپ کے منتخب کردہ کلینک کا مجاز عملہ دیکھ سکتا ہے تاکہ وہ آپ کو جواب دے سکیں، اور مقررہ مدت کے بعد حذف کر دی جاتی ہیں۔ "
          "انہیں AI ماڈلز کی تربیت کے لیے استعمال نہیں کیا جاتا۔ آپ کسی بھی وقت رک سکتے ہیں، آواز کے بجائے لکھ سکتے ہیں، "
          "اور اپنا ڈیٹا حذف کروا سکتے ہیں۔ آواز کی ریکارڈنگ محفوظ کرنا اختیاری ہے۔",
    "ur-Latn": "Aap ki madad ke liye MediVoice aap ki baat (awaaz ya likh kar) ko process kar ke clinic ke liye transcript "
               "aur khulasa banaye ga. Aap ki maloomat encrypted rakhi jati hain; yeh, aap ke naam aur rabtay ki tafseelat ke saath, sirf aap aur aap ke muntakhib kardah clinic ka mujaz staff dekh sakta hai taake woh aap ko jawab de sakein, aur "
               "muqarrara muddat ke baad delete kar di jati hain. Inhein AI models ki training ke liye istemal nahi "
               "kiya jata. Aap kisi bhi waqt ruk sakte hain, awaaz ke bajaye likh sakte hain, aur apna data delete "
               "karwa sakte hain. Awaaz ki recording mehfooz karna ikhtiyari hai.",
}
YES_RE = r"^(yes|yeah|yep|yup|haan|han|haa|jee|ji|jee haan|ji haan|ہاں|جی|جی ہاں)\b"
NO_RE = r"^(no|nope|nah|nahi|nahin|nai|jee nahi|ji nahi|نہیں|جی نہیں)\b"
