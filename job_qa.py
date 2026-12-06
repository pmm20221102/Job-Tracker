"""Answer questions about saved jobs using local retrieval and verified sources."""
from dataclasses import dataclass, replace
import re
from typing import Callable

from job_qa_model import QUESTION_LIMIT, Criterion, ModelAnswer, OllamaJobModel, QueryPlan
from job_search import JobDocument, JobSearch, _exact_terms, _matched_terms, _requirement_text, _tokens


_SOURCE_LIMIT = 5
_CLAUSE_BREAK = re.compile(r"[\n;；,，。！？]+|(?<=[.!?])\s+|\b(?:but|aber)\b", re.IGNORECASE)
_NEGATION = re.compile(
    r"\b(?:no|not|without|kein(?:e|en|er|es)?|nicht|ohne)\b|不要求|无需|不需要|不必|无须",
    re.IGNORECASE,
)
_OPTIONAL = re.compile(
    r"\b(?:preferred|optional|a plus|nice.to.have|von vorteil|wünschenswert|bonus)\b|加分|优先",
    re.IGNORECASE,
)
_EXPLICIT_REQUIREMENT = re.compile(
    r"\b(?:required|require(?:s|ment)?|erforderlich|verlangt|voraussetzung)\b|要求|必须|必需",
    re.IGNORECASE,
)
_HARD_CONTEXT = re.compile(
    r"\b(?:must|required|mandatory|need(?:s|ed)?|only|exclusively|muss|müssen|zwingend|"
    r"erforderlich|verlangt|verlangen|voraussetzung(?:en)?|unbedingt|nur)\b|"
    r"必须|硬性|只看|只找|仅限|要求|需要|必需|至少",
    re.IGNORECASE,
)
_LEVEL_IN_QUESTION = re.compile(
    r"(?P<language>德语|英语|deutsch\w*|german|englisch\w*|english)\s*"
    r"(?:(?:mindestens|at least|niveau|level|auf|水平|至少)\s*){0,3}[:：-]?\s*(?P<level>[abc][12])\b",
    re.IGNORECASE,
)
_CITATION = re.compile(r"\[(\d+)\]")
_REQUIRED_BLOCK = re.compile(
    r"(?:required(?: qualifications?)?|must.have|pflichtanforderungen|voraussetzungen|硬性要求|必需)\s*[:：]\s*[^.!?。！？]+",
    re.IGNORECASE,
)
_ACTION_OR_LINK = re.compile(
    r"https?://|\bwww\.|\b(?:i|we)\s+(?:have\s+)?(?:applied|submitted|sent)\b|"
    r"\b(?:ich|wir)\s+(?:habe|haben)\s+[^.]{0,80}(?:beworben|gesendet|eingereicht)\b|"
    r"已(?:经)?(?:替你|帮你)?(?:投递|提交|发送|申请)",
    re.IGNORECASE,
)
_UNPROVEN_EXCLUSION = re.compile(
    r"只(?:要求|需)|符合.{0,18}排除|满足.{0,10}排除|无需|不要求|"
    r"\b(?:only requires?|does not require|meets? (?:your |the )?exclusion|"
    r"nur (?:benötigt|erfordert)|nicht erforderlich)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class QARecommendation:
    job_id: int
    title: str
    company: str
    location: str
    explanation: str
    quotes: tuple[str, ...]
    unknown_exclusions: tuple[str, ...] = ()


@dataclass(frozen=True)
class QAResult:
    criteria: QueryPlan
    answer: str
    recommendations: tuple[QARecommendation, ...]


def _text(value: str) -> str:
    return " ".join(value.split())


def _normalize_terms(criterion: Criterion) -> Criterion:
    levels = tuple(
        f"{match['language']} {match['level']}" for match in _LEVEL_IN_QUESTION.finditer(criterion.text)
    )
    if levels:
        expected = {tuple(_tokens(level, query=True)) for level in levels}
        actual = {tuple(_tokens(option, query=True)) for option in criterion.terms}
        return criterion if actual == expected else replace(criterion, terms=levels)

    anchors = _exact_terms(set(_tokens(criterion.text, query=True)))
    if not anchors:
        return criterion
    alternatives = bool(re.search(r"\b(?:or|oder)\b|或者|或|/|／", criterion.text, re.I))
    related = tuple(
        alias for alias in criterion.terms
        if (alias_terms := _exact_terms(set(_tokens(alias, query=True))))
        and (alias_terms <= anchors if alternatives else alias_terms == anchors)
    )
    covered = set().union(*(_exact_terms(set(_tokens(alias, query=True))) for alias in related))
    if covered == anchors:
        return replace(criterion, terms=related)
    return replace(criterion, terms=(tuple(sorted(anchors)) if alternatives else (" ".join(sorted(anchors)),)))


def _prepare_plan(question: str, plan: QueryPlan) -> QueryPlan:
    required = []
    topic_queries = []
    preferences = [item.text.casefold() for item in plan.preferred]
    excluded = [item.text.casefold() for item in plan.excluded]
    clauses = _CLAUSE_BREAK.split(question.casefold())
    for criterion in plan.required:
        value = criterion.text.casefold()
        if any(value in other for other in [*preferences, *excluded]):
            continue
        location = re.compile(
            r"(?:\b(?:in|near|around|im|bei|nahe)\s+|在)\s*"
            + re.escape(value) + r"|" + re.escape(value) + r"\s*(?:附近|周边)",
        )
        contexts = [clause for clause in clauses if value in clause]
        location_only = bool(re.match(r"^(?:(?:in|near|around|im|bei|nahe)\s+|在)", value))
        location_only = location_only or any(location.search(clause) for clause in contexts)
        association = re.compile(r"\b(?:with|mit)\s+" + re.escape(value))
        explicit_list = any(value in block for block in _REQUIRED_BLOCK.findall(question.casefold()))
        if location_only or explicit_list or any(
            _HARD_CONTEXT.search(clause) or association.search(clause) for clause in contexts
        ):
            if location_only:
                # The city itself is quoted from the question. Model aliases cannot broaden it.
                nearby = re.compile(r"^(?:in|near|around|im|bei|nahe|在)\s*", re.I)
                place = re.sub(r"\s*(?:附近|周边)$", "", nearby.sub("", criterion.text))
                aliases = {"munich": "münchen", "munchen": "münchen", "münchen": "munich"}
                terms = (place, aliases[place.casefold()]) if place.casefold() in aliases else (place,)
                criterion = replace(criterion, terms=terms, location_only=True)
            required.append(_normalize_terms(criterion))
        else:
            topic_queries.append(criterion.text)
    queries = tuple(dict.fromkeys([*topic_queries, *plan.queries]))[:4]
    return QueryPlan(
        tuple(required), tuple(map(_normalize_terms, plan.preferred)),
        tuple(map(_normalize_terms, plan.excluded)), queries,
    )


def _candidate_texts(document: JobDocument) -> list[str]:
    return [
        document.title, document.company, document.location,
        *_CLAUSE_BREAK.split(document.description),
        *_CLAUSE_BREAK.split(_requirement_text(document.requirements)),
    ]


def _evidence(lines: list[str], criterion: Criterion, *, required: bool = False) -> str | None:
    options = [set(_tokens(alias, query=True)) for alias in (criterion.terms or (criterion.text,))]
    for line in lines:
        if not line.strip() or _NEGATION.search(line):
            continue
        if (required or _EXPLICIT_REQUIREMENT.search(criterion.text)) and _OPTIONAL.search(line):
            continue
        tokens = _tokens(line)
        if any(terms and _matched_terms(terms, tokens) == terms for terms in options):
            return _text(line)
    return None


def _grounded_excerpts(document: JobDocument, candidates: list[str]) -> list[str]:
    originals = [
        _text(value) for value in (document.title, document.company, document.location,
                                  document.description, _requirement_text(document.requirements))
    ]
    excerpts: list[str] = []
    for candidate in candidates:
        for fragment in candidate.split("…"):
            part = _text(fragment).removeprefix("Gespeicherte Anforderung: ")
            if part and any(part in value for value in originals):
                excerpt = part[:220].rstrip()
                if excerpt not in excerpts:
                    excerpts.append(excerpt)
    return excerpts[:5]


def _empty_result(question: str, plan: QueryPlan, *, evidence_missing: bool = False) -> QAResult:
    if re.search(r"[\u3400-\u9fff]", question):
        message = (
            "模型没有返回可核对的职位引文，暂时无法给出有依据的推荐。"
            if evidence_missing else "已保存的职位中没有找到有足够证据的匹配。要求未写明的职位无法确认。"
        )
    elif re.search(r"\b(welche|welcher|zeige|suche|stellen|anforderungen|möchte|bitte)\b", question, re.I):
        message = (
            "Das Modell hat keine überprüfbaren Stellenzitate geliefert."
            if evidence_missing else "Keine gespeicherte Stelle erfüllt die belegbaren Suchbedingungen."
        )
    else:
        message = (
            "The model returned no verifiable quotes, so there is no grounded recommendation."
            if evidence_missing else "No saved job has enough evidence to confirm a match."
        )
    return QAResult(plan, message, ())


def _verified_answer(
    question: str, plan: QueryPlan, response: ModelAnswer, sources: list[dict],
) -> QAResult:
    by_id = {source["job_id"]: source for source in sources}
    recommendations = []
    seen = set()
    for finding in response.findings:
        source = by_id.get(finding.job_id)
        if source is None or finding.job_id in seen:
            continue
        supplied = set(map(_text, source["evidence"]))
        quotes = tuple(dict.fromkeys(
            quote for quote in map(_text, finding.quotes) if quote and quote in supplied
        ))
        if not quotes:
            continue
        citations = {int(value) for value in _CITATION.findall(finding.explanation)}
        if citations - {finding.job_id}:
            continue
        explanation = finding.explanation if _grounded_text(finding.explanation, source, quotes) else ""
        recommendations.append(QARecommendation(
            finding.job_id, source["title"], source["company"], source["location"],
            explanation, quotes, tuple(source["unknown_exclusions"]),
        ))
        seen.add(finding.job_id)
    if not recommendations:
        return _empty_result(question, plan, evidence_missing=True)
    citations = {int(value) for value in _CITATION.findall(response.answer)}
    answer = ""
    if citations and citations <= seen:
        cited_sources = [by_id[recommendation.job_id] for recommendation in recommendations
                         if recommendation.job_id in citations]
        cited_quotes = tuple(quote for recommendation in recommendations
                             if recommendation.job_id in citations for quote in recommendation.quotes)
        available = {
            field: " ".join(source[field] for source in cited_sources)
            for field in ("title", "company", "location", "text")
        }
        available["unknown_exclusions"] = [
            item for source in cited_sources for item in source["unknown_exclusions"]
        ]
        if _grounded_text(response.answer, available, cited_quotes):
            answer = response.answer
    if not answer or (_is_chinese(question) and not _is_chinese(answer)):
        references = ", ".join(f"[{item.job_id}]" for item in recommendations)
        if _is_chinese(question):
            answer = f"根据已保存的职位描述，可以优先查看 {references}。"
        elif re.search(r"\b(welche|welcher|zeige|suche|stellen|anforderungen|möchte|bitte)\b", question, re.I):
            answer = f"Diese gespeicherten Stellen haben überprüfbare Belege: {references}."
        else:
            answer = f"These saved jobs have verifiable evidence: {references}."
    return QAResult(plan, answer, tuple(recommendations))


def _is_chinese(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def _grounded_text(text: str, source: dict, quotes: tuple[str, ...]) -> bool:
    if _ACTION_OR_LINK.search(text) or (source["unknown_exclusions"] and _UNPROVEN_EXCLUSION.search(text)):
        return False
    terms = _exact_terms(set(_tokens(_CITATION.sub("", text))))
    known = _tokens(" ".join((
        source["title"], source["company"], source["location"],
        *quotes, *source["unknown_exclusions"],
    )))
    return terms <= set(known)


class JobQA:
    def __init__(
        self, db_path: str, *, search: JobSearch | None = None,
        model_factory: Callable[[str], OllamaJobModel] = OllamaJobModel,
    ):
        self._db_path = db_path
        self._search = search
        self._model_factory = model_factory

    def ask(
        self, question: str, documents: list[JobDocument], *, model: str = "mistral",
        on_progress: Callable[[str], None] | None = None,
        on_plan: Callable[[QueryPlan], None] | None = None,
        is_current: Callable[[], bool] | None = None,
    ) -> QAResult:
        question = question.strip()
        if not question or len(question) > QUESTION_LIMIT:
            raise ValueError(f"Bitte eine Frage mit 1–{QUESTION_LIMIT} Zeichen eingeben.")

        def check_current():
            if is_current is not None and not is_current():
                raise InterruptedError("Job question cancelled")

        def progress(stage: str):
            check_current()
            if on_progress is not None:
                on_progress(stage)

        if not documents:
            return _empty_result(question, QueryPlan((), (), (), ()))
        client = self._model_factory(model)
        progress("parse")
        plan = _prepare_plan(question, client.parse_question(question))
        check_current()
        if on_plan is not None:
            on_plan(plan)
        progress("retrieve")
        sources = self._retrieve(documents, plan, question, is_current)
        check_current()
        if not sources:
            return _empty_result(question, plan)
        progress("answer")
        response = client.answer_question(question, plan, sources)
        check_current()
        return _verified_answer(question, plan, response, sources)

    def _retrieve(
        self, documents: list[JobDocument], plan: QueryPlan, question: str,
        is_current: Callable[[], bool] | None,
    ) -> list[dict]:
        candidates = []
        criteria_evidence = {}
        preferred_count = {}
        for document in documents:
            lines = _candidate_texts(document)
            required = [
                _evidence([document.location] if criterion.location_only else lines, criterion, required=True)
                for criterion in plan.required
            ]
            if not all(required) or any(_evidence(lines, criterion) for criterion in plan.excluded):
                continue
            preferred = [
                excerpt for criterion in plan.preferred if (excerpt := _evidence(lines, criterion))
            ]
            candidates.append(document)
            criteria_evidence[document.job_id] = [*filter(None, required), *preferred]
            preferred_count[document.job_id] = len(preferred)
        if not candidates or (is_current is not None and not is_current()):
            return []

        # An FTS connection is thread-affine. Each question owns its keyword index.
        search = self._search if self._search is not None else JobSearch(self._db_path)
        queries = plan.queries or (question,)
        ranks: dict[int, float] = {}
        excerpts: dict[int, str] = {}
        keyword_hits = {}
        for query in queries:
            for rank, hit in enumerate(search.keyword_search(candidates, query)):
                ranks[hit.job_id] = ranks.get(hit.job_id, 0) + 1 / (1 + rank)
                keyword_hits.setdefault(hit.job_id, hit)
                if hit.evidence:
                    excerpts.setdefault(hit.job_id, hit.evidence)

        combined = search.semantic_search(
            candidates, queries[0], list(keyword_hits.values()), is_current=is_current,
        ) or []
        semantic_rank = 0
        for hit in combined:
            if hit.kind == "semantic":
                ranks[hit.job_id] = ranks.get(hit.job_id, 0) + 0.6 / (1 + semantic_rank)
                semantic_rank += 1
                if hit.evidence:
                    excerpts.setdefault(hit.job_id, hit.evidence)

        ranked = sorted(
            (document for document in candidates if
             document.job_id in ranks or plan.required or preferred_count[document.job_id]),
            key=lambda document: (
                -(ranks.get(document.job_id, 0) + 0.35 * preferred_count[document.job_id]),
                document.job_id,
            ),
        )[:_SOURCE_LIMIT]
        sources = []
        excluded_languages = {
            term for criterion in plan.excluded
            if (level := _LEVEL_IN_QUESTION.search(criterion.text))
            for term in _tokens(level["language"])
        }
        for document in ranked:
            clauses = _CLAUSE_BREAK.split(document.description)
            language_evidence = [
                line for line in clauses if excluded_languages.intersection(_tokens(line))
            ][:2]
            introduction = next(
                (line for line in clauses if line.strip()), document.title,
            )
            sources.append({
                "job_id": document.job_id,
                "title": document.title,
                "company": document.company,
                "location": document.location,
                "text": document.description[:1300],
                "evidence": _grounded_excerpts(
                    document,
                    [*criteria_evidence[document.job_id], *language_evidence,
                     excerpts.get(document.job_id, ""), introduction],
                ),
                "unknown_exclusions": [criterion.text for criterion in plan.excluded],
            })
        return sources
