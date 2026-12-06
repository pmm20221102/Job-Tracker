"""JobTracker data models using dataclasses."""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Optional


class JobStatus(Enum):
    PENDING = "待投递"
    APPLIED = "已投递"
    INTERVIEWING = "面试中"
    REJECTED = "已拒绝"
    OFFERED = "已offer"
    ACCEPTED = "已接受"


class ProcessingStatus(Enum):
    IMPORTED = "imported"
    DESCRIPTION_PENDING = "description_pending"
    DESCRIPTION_FETCHING = "description_fetching"
    DESCRIPTION_FETCHED = "description_fetched"
    DESCRIPTION_FAILED = "description_failed"
    ANALYSIS_PENDING = "analysis_pending"
    ANALYSIS_RUNNING = "analysis_running"
    ANALYSIS_COMPLETED = "analysis_completed"
    ANALYSIS_FAILED = "analysis_failed"


def _now_iso() -> str:
    return datetime.now().isoformat()


@dataclass
class Job:
    company: str
    title: str
    id: Optional[int] = None
    url: Optional[str] = None
    status: str = JobStatus.PENDING.value
    salary: Optional[str] = None
    location: Optional[str] = None
    applied_date: Optional[str] = None
    notes: Optional[str] = None
    source: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    # New fields for automation
    processing_status: Optional[str] = None
    jd_language: Optional[str] = None
    match_score: Optional[int] = None
    verdict: Optional[str] = None
    last_analyzed_at: Optional[str] = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = _now_iso()
        if self.updated_at is None:
            self.updated_at = _now_iso()
        if self.processing_status is None:
            self.processing_status = ProcessingStatus.IMPORTED.value

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


Job.STATUSES = [s.value for s in JobStatus]
Job.PROCESSING_STATUSES = [s.value for s in ProcessingStatus]


@dataclass
class CoverLetter:
    job_id: int
    content: str
    id: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = _now_iso()
        if self.updated_at is None:
            self.updated_at = _now_iso()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CoverLetter":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class JobDescription:
    job_id: int
    content: str
    id: Optional[int] = None
    source_url: Optional[str] = None
    source: Optional[str] = None
    fetched_at: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    # New fields for automation
    detected_language: Optional[str] = None
    structured_requirements_json: Optional[str] = None
    fetch_status: Optional[str] = None
    fetch_error: Optional[str] = None

    def __post_init__(self):
        if self.fetched_at is None:
            self.fetched_at = _now_iso()
        if self.created_at is None:
            self.created_at = _now_iso()
        if self.updated_at is None:
            self.updated_at = _now_iso()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "JobDescription":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class MatchResult:
    job_id: int
    resume_text: str
    composite_score: int
    grade: str
    tech_score: int
    experience_score: int
    education_score: int
    location_score: int
    salary_score: int
    matched_skills: str = "[]"
    missing_skills: str = "[]"
    reasons: str = "{}"
    llm_enhanced: bool = False
    id: Optional[int] = None
    created_at: Optional[str] = None
    # New fields for automation
    resume_id: Optional[int] = None
    overall_score: Optional[int] = None
    verdict: Optional[str] = None
    confidence: Optional[str] = None
    detected_jd_language: Optional[str] = None
    category_scores_json: Optional[str] = None
    requirement_matches_json: Optional[str] = None
    gap_analysis_json: Optional[str] = None
    risk_points_json: Optional[str] = None
    interview_talking_points_json: Optional[str] = None
    analysis_status: Optional[str] = None
    analysis_error: Optional[str] = None
    updated_at: Optional[str] = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = _now_iso()
        if self.updated_at is None:
            self.updated_at = _now_iso()
        if self.overall_score is None:
            self.overall_score = self.composite_score
        if self.verdict is None:
            # Map grade to verdict
            grade_map = {
                "Excellent Match": "highly_suitable",
                "Good Match": "suitable_with_gaps",
                "Moderate Match": "partially_suitable",
                "Poor Match": "weak_fit",
            }
            self.verdict = grade_map.get(self.grade, "weak_fit")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MatchResult":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Resume:
    file_name: str
    file_path: str
    extracted_text: str
    id: Optional[int] = None
    detected_language: Optional[str] = None
    structured_resume_json: Optional[str] = None
    is_default: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = _now_iso()
        if self.updated_at is None:
            self.updated_at = _now_iso()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Resume":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
