"""Grounded health-education answers with citations; abstains when evidence is insufficient (FR-05)."""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session

from ..config import get_settings
from ..llm import client as llm
from .retriever import BM25Retriever, QdrantRetriever, tokenize
from .sources import Chunk, load_approved_chunks

log = logging.getLogger(__name__)
MAX_SOURCE_AGE_DAYS = 3 * 365

DISCLAIMER = {
    "en": "This is general health information, not a diagnosis or treatment advice.",
    "ur": "یہ عمومی صحت کی معلومات ہیں، تشخیص یا علاج کا مشورہ نہیں۔",
    "ur-Latn": "Yeh aam sehat ki maloomat hai, tashkhees ya ilaj ka mashwara nahi.",
}
ENGLISH_ONLY_NOTE = {
    "ur": "(یہ معلومات فی الحال صرف انگریزی میں دستیاب ہیں)",
    "ur-Latn": "(Yeh maloomat filhal sirf English mein dastiyab hain)",
}
ABSTAIN = {
    "en": "I don't have approved information to answer that reliably. Please ask your clinician — I can add "
          "this question to your summary for them.",
    "ur": "میرے پاس اس سوال کا قابلِ اعتماد جواب دینے کے لیے منظور شدہ معلومات نہیں ہیں۔ براہِ کرم اپنے ڈاکٹر سے پوچھیں — "
          "میں یہ سوال آپ کے خلاصے میں شامل کر سکتا ہوں۔",
    "ur-Latn": "Mere paas is sawal ka qabil-e-aitmaad jawab dene ke liye manzoor shuda maloomat nahi hain. "
               "Barah-e-karam apne doctor se poochein — main yeh sawal aap ke khulasay mein shamil kar sakta hoon.",
}

ANSWER_SYSTEM = (
    "You are a health-education assistant. Answer ONLY using the provided sources. Keep it to 2-4 short, plain "
    "sentences. Never diagnose, never recommend starting, stopping or changing medicines or doses. If the sources do "
    "not answer the question, or they disagree, set abstain=true. Reply in the language code: {lang} "
    "(ur = Urdu script, ur-Latn = Roman Urdu, en = English). cited_chunk_ids must list the chunks you used."
)
ANSWER_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["abstain", "answer", "cited_chunk_ids"],
    "properties": {"abstain": {"type": "boolean"}, "answer": {"type": "string"},
                   "cited_chunk_ids": {"type": "array", "items": {"type": "string"}}},
}


@dataclass
class EducationAnswer:
    abstained: bool
    text: str
    citations: list[dict] = field(default_factory=list)
    index_version: str = ""
    generator: str = ""
    reason: str = ""


class RagService:
    def __init__(self):
        self._lock = threading.Lock()
        self.retriever = None
        self.sources = {}

    def rebuild(self, db: Session) -> str:
        chunks, sources = load_approved_chunks(db)
        s = get_settings()
        with self._lock:
            if s.rag_backend == "qdrant" and chunks:
                try:
                    self.retriever = QdrantRetriever(chunks, s.qdrant_url)
                except Exception as exc:  # noqa: BLE001 - fall back rather than fail closed on education
                    log.warning("Qdrant backend unavailable (%s); using BM25", exc)
                    self.retriever = BM25Retriever(chunks)
            else:
                self.retriever = BM25Retriever(chunks)
            self.sources = {k: {"source_id": v.id, "title": v.title, "publisher": v.publisher, "url": v.url,
                                "review_date": v.review_date} for k, v in sources.items()}
        return self.retriever.version

    @property
    def index_version(self) -> str:
        return self.retriever.version if self.retriever else "empty"

    def _is_current(self, source_id: str) -> bool:
        try:
            reviewed = datetime.strptime(self.sources[source_id]["review_date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            return False
        return (date.today() - reviewed).days <= MAX_SOURCE_AGE_DAYS

    def answer(self, question: str, lang: str) -> EducationAnswer:
        lang = lang if lang in DISCLAIMER else "en"
        if not self.retriever or not self.retriever.chunks:
            return EducationAnswer(True, ABSTAIN[lang], index_version=self.index_version, reason="empty_index")
        hits = [(c, s) for c, s in self.retriever.search(question, k=4) if self._is_current(c.source_id)]
        min_score = get_settings().rag_min_score
        if not hits or hits[0][1] < min_score:
            return EducationAnswer(True, ABSTAIN[lang], index_version=self.index_version, reason="insufficient_retrieval")
        hits = [(c, s) for c, s in hits if s >= min_score * 0.6][:3]

        if llm.enabled():
            ans = self._answer_llm(question, lang, hits)
            if ans is not None:
                return ans
        return self._answer_extractive(question, lang, hits)

    def _citations(self, chunks: list[Chunk]) -> list[dict]:
        seen, out = set(), []
        for c in chunks:
            if c.source_id not in seen:
                seen.add(c.source_id)
                out.append({**self.sources[c.source_id], "chunk_id": c.chunk_id, "section": c.heading})
        return out

    def _answer_llm(self, question: str, lang: str, hits) -> EducationAnswer | None:
        context = "\n\n".join(f"[{c.chunk_id}] {c.heading}: {c.text}" for c, _ in hits)
        try:
            out = llm.chat_json(ANSWER_SYSTEM.format(lang=lang), f"Sources:\n{context}\n\nQuestion: {question}",
                                ANSWER_SCHEMA)
        except llm.LLMUnavailable:
            return None
        valid_ids = {c.chunk_id for c, _ in hits}
        cited = [c for c, _ in hits if c.chunk_id in set(out.get("cited_chunk_ids", [])) & valid_ids]
        if out.get("abstain") or not cited or not out.get("answer", "").strip():
            return EducationAnswer(True, ABSTAIN[lang], index_version=self.index_version,
                                   generator=llm.model_version(), reason="model_abstained_or_uncited")
        return EducationAnswer(False, f"{out['answer'].strip()} {DISCLAIMER[lang]}", self._citations(cited),
                               self.index_version, f"llm:{llm.model_version()}:prompt-{llm.PROMPT_VERSION}")

    def _answer_extractive(self, question: str, lang: str, hits) -> EducationAnswer:
        """Deterministic fallback: quote the most relevant sentences verbatim from the top source."""
        q_terms = set(tokenize(question))
        top_chunk = hits[0][0]
        sentences = re.split(r"(?<=[.!?])\s+", top_chunk.text)
        ranked = sorted(range(len(sentences)), key=lambda i: -len(q_terms & set(tokenize(sentences[i]))))
        keep = sorted(ranked[:3])
        body = " ".join(sentences[i] for i in keep)
        prefix = f"{ENGLISH_ONLY_NOTE[lang]} " if lang in ENGLISH_ONLY_NOTE else ""
        return EducationAnswer(False, f"{prefix}{body} {DISCLAIMER[lang]}", self._citations([top_chunk]),
                               self.index_version, "extractive")


rag_service = RagService()
