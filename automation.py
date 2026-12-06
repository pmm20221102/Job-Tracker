"""Automated pipeline for batch job processing.

Handles: JD fetch → language detection → requirement parsing → resume matching.
"""

import json
import logging
import threading
import time
from datetime import datetime
from typing import Optional, Callable, List

from models import Job, JobDescription, MatchResult, Resume, ProcessingStatus
from resume_matcher import match_resume_to_job
from scraper import scrape_job_description
from database import Database

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now().isoformat()


def detect_language(text: str) -> str:
    """Detect if text is German, English, or mixed.

    Simple heuristic based on common German words.
    """
    if not text:
        return "unknown"

    german_indicators = [
        "und", "die", "der", "das", "ist", "ein", "eine", "für", "mit",
        "auf", "von", "bei", "nach", "über", "unter", "zwischen",
        "kenntnisse", "erfahrung", "anforderung", "qualifikation",
        "wünschenswert", "erforderlich", "verantwortung", "aufgaben",
        "stelle", "unternehmen", "team", "projekt",
        "arbeitsort", "remote", "hybrid", "vor ort",
    ]

    english_indicators = [
        "the", "and", "is", "are", "for", "with", "this", "that",
        "experience", "requirement", "qualification", "responsibility",
        "skills", "knowledge", "ability", "team", "project",
        "remote", "hybrid", "onsite", "position", "company",
    ]

    text_lower = text.lower()
    words = set(text_lower.split())

    german_count = sum(1 for w in german_indicators if w in words)
    english_count = sum(1 for w in english_indicators if w in words)

    total = german_count + english_count
    if total == 0:
        return "unknown"

    german_ratio = german_count / total
    english_ratio = english_count / total

    if german_ratio > 0.6:
        return "de"
    elif english_ratio > 0.6:
        return "en"
    else:
        return "mixed"


def fetch_job_description(job: Job, db: Database, timeout: int = 60) -> Optional[JobDescription]:
    """Fetch job description from URL and save to database.

    Synchronous version that waits for the fetch to complete.

    Returns the saved JobDescription or None on failure.
    """
    if not job.url:
        logger.warning("Job %d has no URL, skipping fetch", job.id)
        return None

    existing = db.get_job_description_by_job_id(job.id)
    if (
        existing and existing.fetch_status == "success"
        and existing.source_url == job.url and existing.content.strip()
    ):
        return existing

    job.processing_status = ProcessingStatus.DESCRIPTION_FETCHING.value
    job.updated_at = _now_iso()
    db.update_job(job)

    done_event = threading.Event()
    result = {"content": None, "error": None}

    def on_result(content, error):
        result["content"] = content
        result["error"] = error
        done_event.set()

    try:
        scrape_job_description(job.url, on_result)
    except Exception as exc:
        on_result(None, str(exc) or type(exc).__name__)

    completed = done_event.wait(timeout=timeout)
    content = (result["content"] or "").strip() if completed else ""
    if not completed:
        fetch_status = "timeout"
        fetch_error = f"Timeout after {timeout}s"
    elif result["error"] or not content:
        fetch_status = "failed"
        fetch_error = result["error"] or "No job description was returned"
    else:
        fetch_status = "success"
        fetch_error = None

    jd = JobDescription(
        job_id=job.id,
        content=content if fetch_status == "success" else "",
        source_url=job.url,
        source=job.source,
        fetch_status=fetch_status,
        fetch_error=fetch_error,
    )
    if fetch_status == "success":
        jd.detected_language = detect_language(content)
        job.jd_language = jd.detected_language
        job.processing_status = ProcessingStatus.DESCRIPTION_FETCHED.value
    else:
        job.processing_status = ProcessingStatus.DESCRIPTION_FAILED.value
        logger.warning("Failed to fetch JD for job %s: %s", job.id, fetch_error)

    jd.id = db.add_job_description(jd)
    job.updated_at = _now_iso()
    db.update_job(job)
    return jd


def analyze_job(job: Job, db: Database, resume: Resume,
                use_llm: bool = True, model: str = "mistral") -> Optional[MatchResult]:
    """Return the saved match result, or None when no description is available."""
    # Get job description
    jd = db.get_job_description_by_job_id(job.id)
    if not jd or not jd.content:
        logger.warning("Job %d has no description, skipping analysis", job.id)
        return None

    # Update processing status
    job.processing_status = ProcessingStatus.ANALYSIS_RUNNING.value
    db.update_job(job)

    try:
        result = match_resume_to_job(
            resume_text=resume.extracted_text,
            job_text=jd.content,
            use_llm=use_llm,
            model=model,
        )

        # Create match result
        mr = MatchResult(
            job_id=job.id,
            resume_text=resume.extracted_text[:5000],
            composite_score=result["composite_score"],
            grade=result["grade"],
            tech_score=result["dimensions"]["tech"]["score"],
            experience_score=result["dimensions"]["experience"]["score"],
            education_score=result["dimensions"]["education"]["score"],
            location_score=result["dimensions"]["location"]["score"],
            salary_score=result["dimensions"]["salary"]["score"],
            matched_skills=json.dumps(result.get("matched_skills", []), ensure_ascii=False),
            missing_skills=json.dumps(result.get("missing_skills", []), ensure_ascii=False),
            reasons=json.dumps({
                k: v["reason"] for k, v in result["dimensions"].items()
            }, ensure_ascii=False),
            llm_enhanced=result.get("llm_enhanced", False),
            resume_id=resume.id,
            overall_score=result["composite_score"],
            verdict=result.get("grade", "Poor Match"),
            confidence=result.get("overall_confidence", "low"),
            detected_jd_language=jd.detected_language,
            category_scores_json=json.dumps({
                "tech": result["dimensions"]["tech"]["score"],
                "experience": result["dimensions"]["experience"]["score"],
                "education": result["dimensions"]["education"]["score"],
                "location": result["dimensions"]["location"]["score"],
                "salary": result["dimensions"]["salary"]["score"],
            }),
            requirement_matches_json=json.dumps(
                result.get("requirements_analysis", []), ensure_ascii=False
            ),
            gap_analysis_json=json.dumps(
                result.get("missing_skills", []), ensure_ascii=False
            ),
            risk_points_json=json.dumps(
                result.get("overall_risk", []), ensure_ascii=False
            ),
            analysis_status="completed",
            updated_at=_now_iso(),
        )

        mr.id = db.save_match_result(mr)

        # Update job
        job.match_score = result["composite_score"]
        job.verdict = result.get("grade", "Poor Match")
        job.last_analyzed_at = _now_iso()
        job.processing_status = ProcessingStatus.ANALYSIS_COMPLETED.value
        job.updated_at = _now_iso()
        db.update_job(job)
    except Exception:
        job.processing_status = ProcessingStatus.ANALYSIS_FAILED.value
        job.updated_at = _now_iso()
        db.update_job(job)
        raise

    logger.info("Analysis completed for job %d: score=%d, verdict=%s",
               job.id, mr.composite_score, mr.verdict)

    return mr


def batch_process_jobs(
    jobs: List[Job],
    db: Database,
    resume: Resume,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    on_complete: Optional[Callable[[int, int], None]] = None,
    use_llm: bool = True,
    model: str = "mistral",
    fetch_descriptions: bool = True,
    run_analysis: bool = True,
):
    """Process multiple jobs in a background thread.

    Args:
        jobs: List of jobs to process
        db: Database instance
        resume: Default resume to use for matching
        on_progress: Callback(current, total, message)
        on_complete: Callback(success_count, fail_count)
        use_llm: Whether to use LLM for analysis
        model: Ollama model name
        fetch_descriptions: Whether to fetch JD from URLs
        run_analysis: Whether to run match analysis
    """
    def _process():
        total = len(jobs)
        success = 0
        fail = 0

        for i, job in enumerate(jobs):
            try:
                if on_progress:
                    on_progress(i + 1, total, f"Processing {job.company} - {job.title}")

                # Step 1: Fetch description if needed
                if fetch_descriptions:
                    jd = fetch_job_description(job, db)
                    if not jd or jd.fetch_status != "success":
                        fail += 1
                        continue

                # Step 2: Run analysis if needed
                if run_analysis:
                    mr = analyze_job(job, db, resume, use_llm=use_llm, model=model)
                    if mr:
                        success += 1
                    else:
                        fail += 1
                else:
                    success += 1

                # Small delay to avoid overwhelming the system
                time.sleep(0.5)

            except Exception as e:
                logger.error("Failed to process job %d: %s", job.id, e)
                fail += 1

        if on_complete:
            on_complete(success, fail)

        logger.info("Batch processing completed: %d success, %d fail out of %d",
                    success, fail, total)

    thread = threading.Thread(target=_process, daemon=True)
    thread.start()
    return thread
