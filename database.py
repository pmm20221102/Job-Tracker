"""SQLite database layer for JobTracker."""

import os
import re
import sqlite3
from typing import TYPE_CHECKING, Optional, List
from pathlib import Path

from models import Job, CoverLetter, JobDescription, MatchResult, Resume

if TYPE_CHECKING:
    from job_search import JobDocument


DEFAULT_DB_DIR = Path.home() / "job-tracker" / "data"
DEFAULT_DB_PATH = DEFAULT_DB_DIR / "jobtracker.db"


class Database:
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            db_path = str(DEFAULT_DB_PATH)
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_tables()

    @staticmethod
    def init_db():
        pass

    def create_job(self, job: Job) -> int:
        return self.add_job(job)

    def save_cover_letter(self, cl: CoverLetter) -> int:
        return self.add_cover_letter(cl)

    def save_job_description(self, jd: JobDescription) -> int:
        if jd.id:
            self.update_job_description(jd)
            return jd.id
        else:
            return self.add_job_description(jd)

    def search_jobs(self, query: str) -> List[Job]:
        if not query:
            return self.get_all_jobs()
        query = f"%{query}%"
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE company LIKE ? OR title LIKE ? OR location LIKE ?",
            (query, query, query)
        ).fetchall()
        return [self._row_to_job(row) for row in rows]

    def _init_tables(self):
        with self.conn:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT,
                    status TEXT NOT NULL DEFAULT '待投递',
                    salary TEXT,
                    location TEXT,
                    applied_date TEXT,
                    notes TEXT,
                    source TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    processing_status TEXT DEFAULT 'imported',
                    jd_language TEXT,
                    match_score INTEGER,
                    verdict TEXT,
                    last_analyzed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS job_search_embeddings (
                    job_id INTEGER PRIMARY KEY,
                    model TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    vector TEXT NOT NULL,
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS cover_letters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS job_descriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    source_url TEXT,
                    fetched_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source TEXT,
                    detected_language TEXT,
                    structured_requirements_json TEXT,
                    fetch_status TEXT DEFAULT 'pending',
                    fetch_error TEXT,
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS match_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    resume_text TEXT NOT NULL,
                    composite_score INTEGER NOT NULL,
                    grade TEXT NOT NULL,
                    tech_score INTEGER NOT NULL,
                    experience_score INTEGER NOT NULL,
                    education_score INTEGER NOT NULL,
                    location_score INTEGER NOT NULL,
                    salary_score INTEGER NOT NULL,
                    matched_skills TEXT DEFAULT '[]',
                    missing_skills TEXT DEFAULT '[]',
                    reasons TEXT DEFAULT '{}',
                    llm_enhanced INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    resume_id INTEGER,
                    overall_score INTEGER,
                    verdict TEXT,
                    confidence TEXT,
                    detected_jd_language TEXT,
                    category_scores_json TEXT,
                    requirement_matches_json TEXT,
                    gap_analysis_json TEXT,
                    risk_points_json TEXT,
                    interview_talking_points_json TEXT,
                    analysis_status TEXT DEFAULT 'completed',
                    analysis_error TEXT,
                    updated_at TEXT,
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE,
                    FOREIGN KEY (resume_id) REFERENCES resumes(id) ON DELETE SET NULL
                );
                CREATE TABLE IF NOT EXISTS resumes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    extracted_text TEXT NOT NULL,
                    detected_language TEXT,
                    structured_resume_json TEXT,
                    is_default INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)

        # Migrations for existing databases
        self._run_migrations()

    def _run_migrations(self):
        """Run safe migrations for existing databases."""
        migrations = [
            ("jobs", "source", "TEXT"),
            ("jobs", "processing_status", "TEXT DEFAULT 'imported'"),
            ("jobs", "jd_language", "TEXT"),
            ("jobs", "match_score", "INTEGER"),
            ("jobs", "verdict", "TEXT"),
            ("jobs", "last_analyzed_at", "TEXT"),
            ("job_descriptions", "source", "TEXT"),
            ("job_descriptions", "detected_language", "TEXT"),
            ("job_descriptions", "structured_requirements_json", "TEXT"),
            ("job_descriptions", "fetch_status", "TEXT DEFAULT 'pending'"),
            ("job_descriptions", "fetch_error", "TEXT"),
            ("match_results", "resume_id", "INTEGER"),
            ("match_results", "overall_score", "INTEGER"),
            ("match_results", "verdict", "TEXT"),
            ("match_results", "confidence", "TEXT"),
            ("match_results", "detected_jd_language", "TEXT"),
            ("match_results", "category_scores_json", "TEXT"),
            ("match_results", "requirement_matches_json", "TEXT"),
            ("match_results", "gap_analysis_json", "TEXT"),
            ("match_results", "risk_points_json", "TEXT"),
            ("match_results", "interview_talking_points_json", "TEXT"),
            ("match_results", "analysis_status", "TEXT DEFAULT 'completed'"),
            ("match_results", "analysis_error", "TEXT"),
            ("match_results", "updated_at", "TEXT"),
        ]

        for table, column, col_type in migrations:
            try:
                self.conn.execute(f"SELECT {column} FROM {table} LIMIT 1")
            except sqlite3.OperationalError:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
                self.conn.commit()

    def close(self):
        if self.conn:
            self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ---- Jobs CRUD ----

    def add_job(self, job: Job) -> int:
        cur = self.conn.execute(
            """INSERT INTO jobs (company, title, url, status, salary, location,
               applied_date, notes, source, created_at, updated_at,
               processing_status, jd_language, match_score, verdict, last_analyzed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (job.company, job.title, job.url, job.status, job.salary,
             job.location, job.applied_date, job.notes, job.source,
             job.created_at, job.updated_at,
             job.processing_status, job.jd_language, job.match_score,
             job.verdict, job.last_analyzed_at),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_job(self, job_id: int) -> Optional[Job]:
        row = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def get_job_by_url(self, url: str) -> Optional[Job]:
        row = self.conn.execute("SELECT * FROM jobs WHERE url = ?", (url,)).fetchone()
        if row:
            return self._row_to_job(row)
        from linkedin_searcher import canonical_job_url

        canonical = canonical_job_url(url)
        if not re.fullmatch(r"https://www\.linkedin\.com/jobs/view/[0-9]+/", canonical):
            return None

        # Older imports can contain slugs or tracking parameters.
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE url LIKE '%linkedin.com/jobs/view/%' ORDER BY id"
        )
        for candidate in rows:
            if canonical_job_url(candidate["url"]) == canonical:
                return self._row_to_job(candidate)
        return None

    def get_all_jobs(self) -> List[Job]:
        rows = self.conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()
        return [self._row_to_job(r) for r in rows]

    def get_job_search_documents(self) -> list["JobDocument"]:
        """Return one search document per saved job."""
        from job_search import JobDocument

        rows = self.conn.execute(
            """WITH ranked_descriptions AS (
                   SELECT jd.job_id, jd.content, jd.structured_requirements_json,
                          ROW_NUMBER() OVER (
                              PARTITION BY jd.job_id ORDER BY jd.updated_at DESC, jd.id DESC
                          ) AS rank
                   FROM job_descriptions AS jd
                   JOIN jobs AS j ON j.id = jd.job_id
                   WHERE length(trim(jd.content, char(9, 10, 13, 32))) > 0
                     AND coalesce(jd.fetch_status, '') NOT IN ('failed', 'timeout')
                     AND (coalesce(trim(jd.source_url), '') = '' OR trim(jd.source_url) = trim(j.url))
               )
               SELECT j.id, j.title, j.company, j.location, jd.content,
                      jd.structured_requirements_json
               FROM jobs AS j
               LEFT JOIN ranked_descriptions AS jd ON jd.job_id = j.id AND jd.rank = 1
               ORDER BY j.id"""
        ).fetchall()
        return [
            JobDocument(
                job_id=row["id"],
                title=row["title"],
                company=row["company"],
                location=row["location"] or "",
                description=row["content"] or "",
                requirements=row["structured_requirements_json"] or "",
            )
            for row in rows
        ]

    def get_all_cover_letters(self) -> dict:
        rows = self.conn.execute(
            "SELECT * FROM cover_letters ORDER BY job_id, updated_at DESC"
        ).fetchall()
        result = {}
        for row in rows:
            cl = self._row_to_cover_letter(row)
            if cl.job_id not in result:
                result[cl.job_id] = cl
        return result

    def get_all_job_descriptions(self) -> dict:
        rows = self.conn.execute(
            """SELECT * FROM job_descriptions ORDER BY job_id,
               CASE WHEN length(trim(content, char(9, 10, 13, 32))) > 0 THEN 0 ELSE 1 END,
               updated_at DESC, id DESC"""
        ).fetchall()
        result = {}
        for row in rows:
            jd = self._row_to_job_description(row)
            if jd.job_id not in result:
                result[jd.job_id] = jd
        return result

    def update_job(self, job: Job) -> bool:
        cur = self.conn.execute(
            """UPDATE jobs SET company=?, title=?, url=?, status=?, salary=?,
               location=?, applied_date=?, notes=?, source=?, updated_at=?,
               processing_status=?, jd_language=?, match_score=?, verdict=?,
               last_analyzed_at=?
               WHERE id=?""",
            (job.company, job.title, job.url, job.status, job.salary,
             job.location, job.applied_date, job.notes, job.source,
             job.updated_at, job.processing_status, job.jd_language,
             job.match_score, job.verdict, job.last_analyzed_at, job.id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_job(self, job_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- CoverLetters CRUD ----

    def add_cover_letter(self, cl: CoverLetter) -> int:
        cur = self.conn.execute(
            "INSERT INTO cover_letters (job_id, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (cl.job_id, cl.content, cl.created_at, cl.updated_at),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_cover_letter(self, cl_id: int) -> Optional[CoverLetter]:
        row = self.conn.execute("SELECT * FROM cover_letters WHERE id = ?", (cl_id,)).fetchone()
        return self._row_to_cover_letter(row) if row else None

    def get_cover_letters_by_job_id(self, job_id: int) -> List[CoverLetter]:
        rows = self.conn.execute("SELECT * FROM cover_letters WHERE job_id = ?", (job_id,)).fetchall()
        return [self._row_to_cover_letter(r) for r in rows]

    def update_cover_letter(self, cl: CoverLetter) -> bool:
        cur = self.conn.execute(
            "UPDATE cover_letters SET content=?, updated_at=? WHERE id=?",
            (cl.content, cl.updated_at, cl.id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_cover_letter(self, cl_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM cover_letters WHERE id = ?", (cl_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- JobDescriptions CRUD ----

    def add_job_description(self, jd: JobDescription) -> int:
        cur = self.conn.execute(
            """INSERT INTO job_descriptions (job_id, content, source_url, source,
               fetched_at, created_at, updated_at, detected_language,
               structured_requirements_json, fetch_status, fetch_error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (jd.job_id, jd.content, jd.source_url, jd.source,
             jd.fetched_at, jd.created_at, jd.updated_at,
             jd.detected_language, jd.structured_requirements_json,
             jd.fetch_status, jd.fetch_error),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_job_description(self, jd_id: int) -> Optional[JobDescription]:
        row = self.conn.execute("SELECT * FROM job_descriptions WHERE id = ?", (jd_id,)).fetchone()
        return self._row_to_job_description(row) if row else None

    def get_job_description_by_job_id(self, job_id: int) -> Optional[JobDescription]:
        row = self.conn.execute(
            """SELECT * FROM job_descriptions WHERE job_id = ? ORDER BY
               CASE WHEN length(trim(content, char(9, 10, 13, 32))) > 0 THEN 0 ELSE 1 END,
               updated_at DESC, id DESC LIMIT 1""",
            (job_id,),
        ).fetchone()
        return self._row_to_job_description(row) if row else None

    def get_job_descriptions_by_job_id(self, job_id: int) -> List[JobDescription]:
        rows = self.conn.execute("SELECT * FROM job_descriptions WHERE job_id = ?", (job_id,)).fetchall()
        return [self._row_to_job_description(r) for r in rows]

    def update_job_description(self, jd: JobDescription) -> bool:
        cur = self.conn.execute(
            """UPDATE job_descriptions SET content=?, source_url=?, source=?,
               fetched_at=?, updated_at=?, detected_language=?,
               structured_requirements_json=?, fetch_status=?, fetch_error=?
               WHERE id=?""",
            (jd.content, jd.source_url, jd.source, jd.fetched_at,
             jd.updated_at, jd.detected_language,
             jd.structured_requirements_json, jd.fetch_status,
             jd.fetch_error, jd.id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_job_description(self, jd_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM job_descriptions WHERE id = ?", (jd_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- MatchResults CRUD ----

    def save_match_result(self, mr: MatchResult) -> int:
        cur = self.conn.execute(
            """INSERT INTO match_results
               (job_id, resume_text, composite_score, grade,
                tech_score, experience_score, education_score, location_score, salary_score,
                matched_skills, missing_skills, reasons, llm_enhanced, created_at,
                resume_id, overall_score, verdict, confidence, detected_jd_language,
                category_scores_json, requirement_matches_json, gap_analysis_json,
                risk_points_json, interview_talking_points_json, analysis_status,
                analysis_error, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (mr.job_id, mr.resume_text, mr.composite_score, mr.grade,
             mr.tech_score, mr.experience_score, mr.education_score,
             mr.location_score, mr.salary_score,
             mr.matched_skills, mr.missing_skills, mr.reasons,
             int(mr.llm_enhanced), mr.created_at,
             mr.resume_id, mr.overall_score, mr.verdict, mr.confidence,
             mr.detected_jd_language, mr.category_scores_json,
             mr.requirement_matches_json, mr.gap_analysis_json,
             mr.risk_points_json, mr.interview_talking_points_json,
             mr.analysis_status, mr.analysis_error, mr.updated_at),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_match_result(self, mr_id: int) -> Optional[MatchResult]:
        row = self.conn.execute("SELECT * FROM match_results WHERE id = ?", (mr_id,)).fetchone()
        return self._row_to_match_result(row) if row else None

    def get_match_results_by_job_id(self, job_id: int) -> List[MatchResult]:
        rows = self.conn.execute(
            "SELECT * FROM match_results WHERE job_id = ? ORDER BY created_at DESC", (job_id,)
        ).fetchall()
        return [self._row_to_match_result(r) for r in rows]

    def get_latest_match_result(self, job_id: int) -> Optional[MatchResult]:
        row = self.conn.execute(
            "SELECT * FROM match_results WHERE job_id = ? ORDER BY created_at DESC LIMIT 1",
            (job_id,)
        ).fetchone()
        return self._row_to_match_result(row) if row else None

    def delete_match_result(self, mr_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM match_results WHERE id = ?", (mr_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- Resumes CRUD ----

    def add_resume(self, resume: Resume) -> int:
        # If setting as default, unset other defaults
        if resume.is_default:
            self.conn.execute("UPDATE resumes SET is_default = 0")
        cur = self.conn.execute(
            """INSERT INTO resumes (file_name, file_path, extracted_text,
               detected_language, structured_resume_json, is_default,
               created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (resume.file_name, resume.file_path, resume.extracted_text,
             resume.detected_language, resume.structured_resume_json,
             int(resume.is_default), resume.created_at, resume.updated_at),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_resume(self, resume_id: int) -> Optional[Resume]:
        row = self.conn.execute("SELECT * FROM resumes WHERE id = ?", (resume_id,)).fetchone()
        return self._row_to_resume(row) if row else None

    def get_default_resume(self) -> Optional[Resume]:
        row = self.conn.execute(
            "SELECT * FROM resumes WHERE is_default = 1 ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        return self._row_to_resume(row) if row else None

    def get_all_resumes(self) -> List[Resume]:
        rows = self.conn.execute("SELECT * FROM resumes ORDER BY is_default DESC, updated_at DESC").fetchall()
        return [self._row_to_resume(r) for r in rows]

    def update_resume(self, resume: Resume) -> bool:
        if resume.is_default:
            self.conn.execute("UPDATE resumes SET is_default = 0")
        cur = self.conn.execute(
            """UPDATE resumes SET file_name=?, file_path=?, extracted_text=?,
               detected_language=?, structured_resume_json=?, is_default=?,
               updated_at=?
               WHERE id=?""",
            (resume.file_name, resume.file_path, resume.extracted_text,
             resume.detected_language, resume.structured_resume_json,
             int(resume.is_default), resume.updated_at, resume.id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete_resume(self, resume_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM resumes WHERE id = ?", (resume_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # ---- Row helpers ----

    @staticmethod
    def _row_to_job(row) -> Job:
        return Job(
            id=row["id"], company=row["company"], title=row["title"],
            url=row["url"], status=row["status"], salary=row["salary"],
            location=row["location"], applied_date=row["applied_date"],
            notes=row["notes"], source=row["source"] if "source" in row.keys() else None,
            created_at=row["created_at"], updated_at=row["updated_at"],
            processing_status=row["processing_status"] if "processing_status" in row.keys() else None,
            jd_language=row["jd_language"] if "jd_language" in row.keys() else None,
            match_score=row["match_score"] if "match_score" in row.keys() else None,
            verdict=row["verdict"] if "verdict" in row.keys() else None,
            last_analyzed_at=row["last_analyzed_at"] if "last_analyzed_at" in row.keys() else None,
        )

    @staticmethod
    def _row_to_cover_letter(row) -> CoverLetter:
        return CoverLetter(
            id=row["id"], job_id=row["job_id"], content=row["content"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_job_description(row) -> JobDescription:
        return JobDescription(
            id=row["id"], job_id=row["job_id"], content=row["content"],
            source_url=row["source_url"], fetched_at=row["fetched_at"],
            source=row["source"] if "source" in row.keys() else None,
            created_at=row["created_at"], updated_at=row["updated_at"],
            detected_language=row["detected_language"] if "detected_language" in row.keys() else None,
            structured_requirements_json=row["structured_requirements_json"] if "structured_requirements_json" in row.keys() else None,
            fetch_status=row["fetch_status"] if "fetch_status" in row.keys() else None,
            fetch_error=row["fetch_error"] if "fetch_error" in row.keys() else None,
        )

    @staticmethod
    def _row_to_match_result(row) -> MatchResult:
        return MatchResult(
            id=row["id"], job_id=row["job_id"], resume_text=row["resume_text"],
            composite_score=row["composite_score"], grade=row["grade"],
            tech_score=row["tech_score"], experience_score=row["experience_score"],
            education_score=row["education_score"], location_score=row["location_score"],
            salary_score=row["salary_score"],
            matched_skills=row["matched_skills"] if "matched_skills" in row.keys() else "[]",
            missing_skills=row["missing_skills"] if "missing_skills" in row.keys() else "[]",
            reasons=row["reasons"] if "reasons" in row.keys() else "{}",
            llm_enhanced=bool(row["llm_enhanced"]) if "llm_enhanced" in row.keys() else False,
            created_at=row["created_at"],
            resume_id=row["resume_id"] if "resume_id" in row.keys() else None,
            overall_score=row["overall_score"] if "overall_score" in row.keys() else None,
            verdict=row["verdict"] if "verdict" in row.keys() else None,
            confidence=row["confidence"] if "confidence" in row.keys() else None,
            detected_jd_language=row["detected_jd_language"] if "detected_jd_language" in row.keys() else None,
            category_scores_json=row["category_scores_json"] if "category_scores_json" in row.keys() else None,
            requirement_matches_json=row["requirement_matches_json"] if "requirement_matches_json" in row.keys() else None,
            gap_analysis_json=row["gap_analysis_json"] if "gap_analysis_json" in row.keys() else None,
            risk_points_json=row["risk_points_json"] if "risk_points_json" in row.keys() else None,
            interview_talking_points_json=row["interview_talking_points_json"] if "interview_talking_points_json" in row.keys() else None,
            analysis_status=row["analysis_status"] if "analysis_status" in row.keys() else None,
            analysis_error=row["analysis_error"] if "analysis_error" in row.keys() else None,
            updated_at=row["updated_at"] if "updated_at" in row.keys() else None,
        )

    @staticmethod
    def _row_to_resume(row) -> Resume:
        return Resume(
            id=row["id"], file_name=row["file_name"], file_path=row["file_path"],
            extracted_text=row["extracted_text"],
            detected_language=row["detected_language"] if "detected_language" in row.keys() else None,
            structured_resume_json=row["structured_resume_json"] if "structured_resume_json" in row.keys() else None,
            is_default=bool(row["is_default"]),
            created_at=row["created_at"], updated_at=row["updated_at"],
        )
