"""Knowledge source registry: parse approved documents, sync metadata to the DB, chunk content.

Safety property: if a document's content hash changes, its approval is reset to `pending` and it is
excluded from retrieval until a clinical safety reviewer re-approves it (PRD §10, §13).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from ..config import get_settings
from ..crypto import sha256
from ..models import KnowledgeSource, utcnow


@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    heading: str
    text: str


def parse_document(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8-sig")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        raise ValueError(f"{path.name}: missing YAML front matter")
    meta = yaml.safe_load(m.group(1)) or {}
    for key in ("id", "title", "publisher", "review_date"):
        if not meta.get(key):
            raise ValueError(f"{path.name}: front matter missing '{key}'")
    return meta, m.group(2).strip()


def chunk_document(source_id: str, body: str) -> list[Chunk]:
    chunks, heading, buf = [], "", []

    def flush():
        if buf:
            chunks.append(Chunk(f"{source_id}#{len(chunks)}", source_id, heading, " ".join(buf).strip()))
            buf.clear()

    for line in body.splitlines():
        if line.startswith("#"):
            flush()
            heading = line.lstrip("#").strip()
        elif line.strip():
            buf.append(line.strip())
    flush()
    return chunks


def sync_sources(db: Session) -> dict:
    """Load documents from the knowledge directory into the registry. Returns a change report."""
    report = {"added": [], "changed_reset_to_pending": [], "unchanged": [], "errors": []}
    for path in sorted(get_settings().knowledge_dir.glob("*.md")):
        try:
            meta, body = parse_document(path)
        except ValueError as exc:
            report["errors"].append(str(exc))
            continue
        digest = sha256(body)
        row = db.get(KnowledgeSource, meta["id"])
        if row is None:
            initial = meta.get("approval_status", "pending")
            row = KnowledgeSource(
                id=meta["id"], content_hash=digest, path=str(path),
                approval_status="approved" if initial == "approved" else "pending",
                approved_by="seed:front-matter" if initial == "approved" else None,
                approved_at=utcnow() if initial == "approved" else None,
            )
            db.add(row)
            report["added"].append(meta["id"])
        elif row.content_hash != digest:
            row.content_hash = digest
            row.approval_status = "pending"
            row.approved_by = None
            row.approved_at = None
            report["changed_reset_to_pending"].append(meta["id"])
        else:
            report["unchanged"].append(meta["id"])
        row.title = meta["title"]
        row.publisher = meta["publisher"]
        row.url = meta.get("url") or meta.get("reference_for_reviewers")
        row.review_date = str(meta["review_date"])
        row.jurisdiction = meta.get("jurisdiction")
        row.license = meta.get("license")
        row.language = meta.get("language", "en")
        row.path = str(path)
    db.commit()
    return report


def load_approved_chunks(db: Session) -> tuple[list[Chunk], dict[str, KnowledgeSource]]:
    sources = {s.id: s for s in db.query(KnowledgeSource).filter_by(approval_status="approved").all()}
    chunks: list[Chunk] = []
    for src in sources.values():
        path = Path(src.path)
        if not path.exists():
            continue
        _, body = parse_document(path)
        if sha256(body) != src.content_hash:
            continue  # modified on disk since approval → never serve unreviewed content
        chunks.extend(chunk_document(src.id, body))
    return chunks, sources
