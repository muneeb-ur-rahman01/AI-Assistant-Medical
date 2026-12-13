"""Retrievers over approved chunks only.

* `BM25Retriever` — dependency-free lexical baseline with multilingual query expansion.
* `QdrantRetriever` — BGE-M3 dense embeddings in Qdrant (PRD §7), enabled with RAG_BACKEND=qdrant.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from ..crypto import sha256
from ..extraction.extractor import lexicon
from ..nlp.matching import find_all
from .sources import Chunk

_TOKEN = re.compile(r"[a-z0-9]+|[؀-ۿ]+")
_STOP = {
    "the", "a", "an", "is", "are", "was", "be", "to", "of", "and", "or", "in", "on", "for", "with", "it", "this",
    "that", "i", "you", "my", "me", "your", "what", "how", "why", "when", "do", "does", "can", "should", "about",
    "tell", "explain", "please", "kya", "hai", "hain", "ke", "ki", "ka", "ko", "se", "mein", "me", "aur", "baare",
    "batain", "bataen", "bataiye", "hota", "hoti", "kaise", "kyun", "if", "have", "has", "get", "there",
}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


def expand_query(query: str) -> str:
    """Map Roman Urdu / Urdu medical terms to canonical English names (e.g. bukhar → fever)."""
    lex = lexicon()
    extra = []
    for group in ("symptoms", "history"):
        for canonical, patterns in lex[group].items():
            if find_all(query.lower(), patterns):
                extra.append(canonical)
    return query + " " + " ".join(extra)


class BM25Retriever:
    name = "bm25"

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize(f"{c.heading} {c.heading} {c.text}") for c in chunks]
        self.avgdl = sum(map(len, self.docs)) / max(1, len(self.docs))
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]
        self.version = "bm25:" + sha256("|".join(sorted(c.chunk_id + sha256(c.text) for c in chunks)))[:12]

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        terms = tokenize(expand_query(query))
        scores = []
        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            s = 0.0
            for t in terms:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            if s > 0:
                scores.append((self.chunks[i], s))
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:k]


class QdrantRetriever:  # pragma: no cover - requires qdrant + FlagEmbedding
    name = "qdrant-bge-m3"
    collection = "medivoice_kb"

    def __init__(self, chunks: list[Chunk], url: str):
        from FlagEmbedding import BGEM3FlagModel
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams

        self.chunks = {c.chunk_id: c for c in chunks}
        self.model = BGEM3FlagModel("BAAI/bge-m3", use_fp16=False)
        self.client = QdrantClient(url=url)
        vectors = self.model.encode([f"{c.heading}. {c.text}" for c in chunks])["dense_vecs"]
        self.client.recreate_collection(self.collection, vectors_config=VectorParams(size=len(vectors[0]),
                                                                                    distance=Distance.COSINE))
        self.client.upsert(self.collection, [
            PointStruct(id=i, vector=v.tolist(), payload={"chunk_id": c.chunk_id}) for i, (c, v) in
            enumerate(zip(chunks, vectors))])
        self.version = "qdrant-bge-m3:" + sha256("|".join(sorted(self.chunks)))[:12]

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        vec = self.model.encode([expand_query(query)])["dense_vecs"][0]
        hits = self.client.search(self.collection, query_vector=vec.tolist(), limit=k)
        # Rescale cosine (0..1) to be comparable with the BM25 abstention threshold.
        return [(self.chunks[h.payload["chunk_id"]], h.score * 5) for h in hits]
