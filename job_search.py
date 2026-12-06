"""Local keyword and semantic retrieval for saved jobs."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import logging
import math
import re
import sqlite3
from typing import Callable
import unicodedata

import requests


logger = logging.getLogger(__name__)
EMBED_MODEL = "bge-m3"
EMBED_URL = "http://127.0.0.1:11434/api/embed"
SEMANTIC_THRESHOLD = 0.65
SEMANTIC_LIMIT = 25
_BATCH_SIZE = 16
_CJK = re.compile(r"[\u3400-\u9fff]+")
_WORD = re.compile(r"[^\W_]+")
_LANGUAGE_LEVEL = re.compile(
    r"\b(german|english)\s*[-:–]?\s*(?:(?:mindestens|at least)\s+)?"
    r"(?:(?:auf|level|niveau)\s+)?([abc][12])\b"
)
_LANGUAGE_LEVEL_TOKEN = re.compile(r"(?:german|english)[abc][12]")
_JOIN_WORDS = frozenset({"and", "und"})
_ALIASES = (
    (re.compile(r"(?<!\w)c\+\+(?!\+)(?=\d|\W|$)"), " cpp "),
    (re.compile(r"(?<!\w)c#(?=\d|\W|$)"), " csharp "),
    (re.compile(r"(?<!\w)\.net\b"), " dotnet "),
    (re.compile(r"\bros[\s-]*2\b"), " ros2 "),
    (re.compile(r"\b(deutsch(?:kenntnisse)?|german)\b|德语"), " german "),
    (re.compile(r"\b(englisch(?:kenntnisse)?|english)\b|英语"), " english "),
)
_EXACT_TERMS = frozenset({
    "c", "cpp", "csharp", "dotnet", "ros", "ros2", "python", "java", "javascript",
    "typescript", "rust", "matlab", "linux", "docker", "kubernetes", "sql", "git",
    "aws", "azure", "cuda", "pytorch", "tensorflow", "german", "english",
    "a1", "a2", "b1", "b2", "c1", "c2",
})
_REQUIREMENT = re.compile(
    r"\b(?:required|must|mandatory|erforderlich|voraussetzung(?:en)?|zwingend)\b|必须|必备",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class JobDocument:
    job_id: int
    title: str
    company: str
    location: str
    description: str
    requirements: str = ""

    @property
    def metadata(self) -> str:
        return " · ".join(field for field in (self.title, self.company, self.location) if field)


@dataclass(frozen=True)
class SearchHit:
    job_id: int
    evidence: str
    kind: str


def _tokens(text: str, *, query: bool = False) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    for pattern, replacement in _ALIASES:
        text = pattern.sub(replacement, text)
    if query:
        text = _LANGUAGE_LEVEL.sub(r"\1\2", text)
    else:
        text = _LANGUAGE_LEVEL.sub(r"\1 \2 \1\2", text)
    tokens = _WORD.findall(_CJK.sub(r" \g<0> ", text))
    return [token for token in tokens if token not in _JOIN_WORDS] if query else tokens


def _exact_terms(terms: set[str]) -> set[str]:
    return {
        term for term in terms
        if term in _EXACT_TERMS or term.isdecimal() or _LANGUAGE_LEVEL_TOKEN.fullmatch(term)
    }


def _requirement_text(raw: str) -> str:
    """Return stored requirement values, without indexing structural JSON keys."""
    if not raw:
        return ""
    try:
        pending = [json.loads(raw)]
    except (ValueError, RecursionError):
        return ""
    strings = []
    while pending:
        value = pending.pop()
        if isinstance(value, str):
            strings.append(value)
        elif isinstance(value, dict):
            pending.extend(reversed(list(value.values())))
        elif isinstance(value, list):
            pending.extend(reversed(value))
    return "\n".join(strings)


def _matched_terms(terms: set[str], tokens: list[str]) -> set[str]:
    matches = terms.intersection(tokens)
    for term in terms - matches:
        if _CJK.fullmatch(term) and any(term in token for token in tokens):
            matches.add(term)
    return matches


def _evidence(document: JobDocument, terms: set[str]) -> str:
    originals = [line.strip() for line in document.description.splitlines() if line.strip()]
    source = [(line, False) for line in [*originals, document.metadata] if line]
    source.extend(
        (line.strip(), True) for line in _requirement_text(document.requirements).splitlines()
        if line.strip()
    )
    remaining = set(terms)
    excerpts = []
    for _ in range(2):
        candidates = [
            (line, structured, _matched_terms(remaining, _tokens(line)))
            for line, structured in source
        ]
        if not candidates:
            break
        line, structured, matched = max(
            candidates,
            key=lambda item: (len(item[2]), not item[1], bool(_REQUIREMENT.search(item[0]))),
        )
        if not matched:
            break
        display = " ".join(line.split())
        if len(display) > 72:
            start, window_matches = max(
                ((index, _matched_terms(matched, _tokens(display[index:index + 72])))
                 for index in range(0, len(display), 36)),
                key=lambda window: len(window[1]),
            )
            end_marker = "…" if start + 72 < len(display) else ""
            display = ("…" if start else "") + display[start:start + 72] + end_marker
            matched = window_matches or matched
        excerpts.append(f"Gespeicherte Anforderung: {display}" if structured else display)
        remaining -= matched
        if not remaining:
            break
    if excerpts:
        return " … ".join(excerpts)
    fallback = " ".join((originals[0] if originals else document.metadata).split())
    return fallback[:160] + ("…" if len(fallback) > 160 else "")


def _unit_vector(value: list) -> list[float]:
    vector = [float(component) for component in value]
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError("Invalid embedding")
    return [component / length for component in vector]


class JobSearch:
    def __init__(self, db_path: str):
        self._db_path = db_path
        self._documents: tuple[JobDocument, ...] = ()
        self._document_tokens: dict[int, list[str]] = {}
        self._fts: sqlite3.Connection | None = None

    def _index(self, documents: tuple[JobDocument, ...]) -> None:
        if documents == self._documents:
            return
        self._documents = documents
        rows = []
        self._document_tokens = {}
        for document in documents:
            metadata = _tokens(document.metadata)
            requirements = _tokens(_requirement_text(document.requirements))
            description = _tokens(document.description)
            self._document_tokens[document.job_id] = metadata + requirements + description
            rows.append((
                document.job_id, " ".join(metadata), " ".join(requirements), " ".join(description),
            ))
        if self._fts is None:
            connection = sqlite3.connect(":memory:")
            try:
                connection.execute("CREATE VIRTUAL TABLE saved_job_fts USING fts5(metadata, requirements, description)")
            except sqlite3.OperationalError:
                connection.close()
                return
            self._fts = connection
        with self._fts:
            self._fts.execute("DELETE FROM saved_job_fts")
            self._fts.executemany(
                "INSERT INTO saved_job_fts(rowid, metadata, requirements, description) VALUES (?, ?, ?, ?)",
                rows,
            )

    def keyword_search(self, documents: list[JobDocument], query: str) -> list[SearchHit]:
        terms = set(_tokens(query, query=True))
        if not terms:
            return []
        self._index(tuple(documents))
        if self._fts is not None and not any(_CJK.fullmatch(term) for term in terms):
            expression = " AND ".join(f'"{term}"' for term in sorted(terms))
            ranked_ids = [
                row[0] for row in self._fts.execute(
                    """SELECT rowid FROM saved_job_fts WHERE saved_job_fts MATCH ?
                       ORDER BY bm25(saved_job_fts, 3, 5, 1), rowid""",
                    (expression,),
                )
            ]
        else:
            ranked_ids = [
                document.job_id for document in documents
                if _matched_terms(terms, self._document_tokens[document.job_id]) == terms
            ]

        # Preserve partial-title/company/location searches from the original field.
        original = query.casefold().strip()
        if len(original) >= 3 and not _exact_terms(terms):
            included = set(ranked_ids)
            ranked_ids.extend(
                document.job_id for document in documents if document.job_id not in included
                and any(original in field.casefold() for field in (
                    document.title, document.company, document.location,
                ))
            )
        by_id = {document.job_id: document for document in documents}
        return [
            SearchHit(job_id, _evidence(by_id[job_id], terms), "keyword") for job_id in ranked_ids
        ]

    def _embed(self, texts: list[str]) -> list[list[float]]:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                EMBED_URL, json={"model": EMBED_MODEL, "input": texts},
                timeout=(1, 45),
            )
            response.raise_for_status()
            return response.json()["embeddings"]

    def _vectors(
        self, documents: list[JobDocument], dimensions: int, is_current: Callable[[], bool],
    ) -> dict[int, list[float]]:
        if self._db_path == ":memory:":
            return self._fill_vectors(documents, dimensions, {}, is_current)
        with closing(sqlite3.connect(self._db_path, timeout=1)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            cached = {
                job_id: (fingerprint, raw)
                for job_id, fingerprint, raw in connection.execute(
                    "SELECT job_id, fingerprint, vector FROM job_search_embeddings WHERE model = ?",
                    (EMBED_MODEL,),
                )
            }
            return self._fill_vectors(documents, dimensions, cached, is_current, connection)

    def _fill_vectors(
        self, documents: list[JobDocument], dimensions: int, cached: dict,
        is_current: Callable[[], bool],
        connection: sqlite3.Connection | None = None,
    ) -> dict[int, list[float]]:
        vectors = {}
        missing = []
        for document in documents:
            text = "\n".join((
                document.metadata, _requirement_text(document.requirements), document.description,
            ))
            fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()
            old_fingerprint, raw = cached.get(document.job_id, (None, "[]"))
            if old_fingerprint == fingerprint:
                try:
                    old_vector = _unit_vector(json.loads(raw))
                    if len(old_vector) == dimensions:
                        vectors[document.job_id] = old_vector
                        continue
                except (ValueError, TypeError, OverflowError):
                    pass
            missing.append((document.job_id, fingerprint, text))

        for start in range(0, len(missing), _BATCH_SIZE):
            if not is_current():
                return {}
            batch = missing[start:start + _BATCH_SIZE]
            returned = self._embed([text for _, _, text in batch])
            if len(returned) != len(batch):
                raise ValueError("Unexpected Ollama batch length")
            rows = []
            for (job_id, fingerprint, _), raw_embedding in zip(batch, returned):
                vector = _unit_vector(raw_embedding)
                if len(vector) != dimensions:
                    raise ValueError("Unexpected Ollama embedding dimensions")
                vectors[job_id] = vector
                rows.append((job_id, EMBED_MODEL, fingerprint, json.dumps(vector)))
            if connection is not None:
                with connection:
                    connection.executemany(
                        """INSERT INTO job_search_embeddings(job_id, model, fingerprint, vector)
                           SELECT id, ?, ?, ? FROM jobs WHERE id = ?
                           ON CONFLICT(job_id) DO UPDATE SET model = excluded.model,
                               fingerprint = excluded.fingerprint, vector = excluded.vector""",
                        [(model, fingerprint, vector, job_id) for job_id, model, fingerprint, vector in rows],
                    )
        return vectors

    def semantic_search(
        self, documents: list[JobDocument], query: str, keyword_hits: list[SearchHit],
        *, is_current: Callable[[], bool] | None = None,
    ) -> list[SearchHit] | None:
        terms = set(_tokens(query, query=True))
        if is_current is None:
            is_current = lambda: True
        if not terms or not documents or not is_current():
            return None
        try:
            query_vector = _unit_vector(self._embed([query])[0])
            if not is_current():
                return None
            vectors = self._vectors(documents, len(query_vector), is_current)
        except (requests.RequestException, sqlite3.Error, KeyError, IndexError, TypeError, ValueError, OverflowError):
            logger.debug("Ollama semantic search unavailable", exc_info=True)
            return None
        if not is_current():
            return None

        exact = _exact_terms(terms)
        existing = {hit.job_id for hit in keyword_hits}
        ranked = []
        for document in documents:
            if document.job_id in existing:
                continue
            text_tokens = _tokens(document.metadata + "\n" + document.description)
            text_tokens.extend(_tokens(_requirement_text(document.requirements)))
            if not exact.issubset(text_tokens):
                continue
            score = sum(left * right for left, right in zip(query_vector, vectors[document.job_id]))
            if score >= SEMANTIC_THRESHOLD:
                ranked.append((score, document))
        ranked.sort(key=lambda result: (-result[0], result[1].job_id))
        return keyword_hits + [
            SearchHit(document.job_id, _evidence(document, terms), "semantic")
            for _, document in ranked[:SEMANTIC_LIMIT]
        ]
