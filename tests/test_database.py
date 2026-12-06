"""Tests for database.py."""

import sys
import os
import sqlite3
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from database import Database
from models import Job, CoverLetter, JobDescription, JobStatus


@pytest.fixture
def db():
    """Create a temporary database for testing."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    database = Database(db_path=tmp.name)
    yield database
    database.close()
    os.unlink(tmp.name)


def _make_job(**overrides) -> Job:
    defaults = {"company": "Acme", "title": "Python Dev"}
    defaults.update(overrides)
    return Job(**defaults)


# ---- Jobs CRUD ----

class TestJobsCRUD:
    def test_add_and_get(self, db):
        job = _make_job()
        job_id = db.add_job(job)
        assert job_id is not None
        fetched = db.get_job(job_id)
        assert fetched is not None
        assert fetched.company == "Acme"
        assert fetched.title == "Python Dev"
        assert fetched.status == JobStatus.PENDING.value

    def test_get_all(self, db):
        db.add_job(_make_job(company="A"))
        db.add_job(_make_job(company="B"))
        jobs = db.get_all_jobs()
        assert len(jobs) == 2
        assert jobs[0].company == "A"
        assert jobs[1].company == "B"

    def test_update(self, db):
        job_id = db.add_job(_make_job())
        job = db.get_job(job_id)
        job.title = "Senior Dev"
        job.status = JobStatus.APPLIED.value
        assert db.update_job(job) is True
        updated = db.get_job(job_id)
        assert updated.title == "Senior Dev"
        assert updated.status == "已投递"

    def test_delete(self, db):
        job_id = db.add_job(_make_job())
        assert db.delete_job(job_id) is True
        assert db.get_job(job_id) is None

    def test_delete_nonexistent(self, db):
        assert db.delete_job(9999) is False

    def test_get_nonexistent(self, db):
        assert db.get_job(9999) is None

    def test_update_nonexistent(self, db):
        job = _make_job(id=9999)
        assert db.update_job(job) is False


# ---- CoverLetters CRUD ----

class TestCoverLettersCRUD:
    def test_add_and_get(self, db):
        job_id = db.add_job(_make_job())
        cl = CoverLetter(job_id=job_id, content="Dear Sir")
        cl_id = db.add_cover_letter(cl)
        fetched = db.get_cover_letter(cl_id)
        assert fetched.content == "Dear Sir"
        assert fetched.job_id == job_id

    def test_get_by_job_id(self, db):
        job_id = db.add_job(_make_job())
        db.add_cover_letter(CoverLetter(job_id=job_id, content="CL 1"))
        db.add_cover_letter(CoverLetter(job_id=job_id, content="CL 2"))
        cls = db.get_cover_letters_by_job_id(job_id)
        assert len(cls) == 2

    def test_update(self, db):
        job_id = db.add_job(_make_job())
        cl_id = db.add_cover_letter(CoverLetter(job_id=job_id, content="old"))
        cl = db.get_cover_letter(cl_id)
        cl.content = "new content"
        assert db.update_cover_letter(cl) is True
        assert db.get_cover_letter(cl_id).content == "new content"

    def test_delete(self, db):
        job_id = db.add_job(_make_job())
        cl_id = db.add_cover_letter(CoverLetter(job_id=job_id, content="x"))
        assert db.delete_cover_letter(cl_id) is True
        assert db.get_cover_letter(cl_id) is None

    def test_get_nonexistent(self, db):
        assert db.get_cover_letter(9999) is None


# ---- JobDescriptions CRUD ----

class TestJobDescriptionsCRUD:
    def test_add_and_get(self, db):
        job_id = db.add_job(_make_job())
        jd = JobDescription(job_id=job_id, content="We need...", source_url="https://x.com")
        jd_id = db.add_job_description(jd)
        fetched = db.get_job_description(jd_id)
        assert fetched.content == "We need..."
        assert fetched.source_url == "https://x.com"

    def test_get_by_job_id(self, db):
        job_id = db.add_job(_make_job())
        db.add_job_description(JobDescription(job_id=job_id, content="desc1"))
        jds = db.get_job_descriptions_by_job_id(job_id)
        assert len(jds) == 1

    def test_update(self, db):
        job_id = db.add_job(_make_job())
        jd_id = db.add_job_description(JobDescription(job_id=job_id, content="old"))
        jd = db.get_job_description(jd_id)
        jd.content = "updated"
        assert db.update_job_description(jd) is True
        assert db.get_job_description(jd_id).content == "updated"

    def test_delete(self, db):
        job_id = db.add_job(_make_job())
        jd_id = db.add_job_description(JobDescription(job_id=job_id, content="x"))
        assert db.delete_job_description(jd_id) is True
        assert db.get_job_description(jd_id) is None


# ---- Foreign key cascade ----

class TestForeignKeyCascade:
    def test_delete_job_cascades_cover_letters(self, db):
        job_id = db.add_job(_make_job())
        cl_id = db.add_cover_letter(CoverLetter(job_id=job_id, content="CL"))
        db.delete_job(job_id)
        assert db.get_cover_letter(cl_id) is None

    def test_delete_job_cascades_job_descriptions(self, db):
        job_id = db.add_job(_make_job())
        jd_id = db.add_job_description(JobDescription(job_id=job_id, content="JD"))
        db.delete_job(job_id)
        assert db.get_job_description(jd_id) is None


# ---- Edge cases ----

class TestEdgeCases:
    def test_empty_fields(self, db):
        job = _make_job(url=None, salary=None, location=None, notes=None)
        job_id = db.add_job(job)
        fetched = db.get_job(job_id)
        assert fetched.url is None
        assert fetched.salary is None

    def test_repeated_delete(self, db):
        job_id = db.add_job(_make_job())
        assert db.delete_job(job_id) is True
        assert db.delete_job(job_id) is False

    def test_context_manager(self):
        import tempfile
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        try:
            with Database(db_path=tmp.name) as db:
                job_id = db.add_job(_make_job())
                assert db.get_job(job_id) is not None
            # Connection should be closed now
        finally:
            os.unlink(tmp.name)

    def test_special_characters(self, db):
        job = _make_job(company="A&B <Corp>", title='Dev "Senior"')
        job_id = db.add_job(job)
        fetched = db.get_job(job_id)
        assert fetched.company == "A&B <Corp>"
        assert fetched.title == 'Dev "Senior"'

    def test_long_notes(self, db):
        long_note = "x" * 10000
        job = _make_job(notes=long_note)
        job_id = db.add_job(job)
        assert db.get_job(job_id).notes == long_note


class TestMigrations:
    def test_migrates_source_columns_for_existing_database(self, tmp_path):
        db_path = tmp_path / "legacy.db"
        connection = sqlite3.connect(db_path)
        connection.executescript(
            """
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT,
                status TEXT NOT NULL,
                salary TEXT,
                location TEXT,
                applied_date TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE job_descriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                source_url TEXT,
                fetched_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE match_results (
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
                matched_skills TEXT,
                missing_skills TEXT,
                reasons TEXT,
                llm_enhanced INTEGER,
                created_at TEXT NOT NULL
            );
            """
        )
        connection.commit()
        connection.close()

        with Database(str(db_path)) as database:
            job_id = database.add_job(_make_job(source="manual"))
            description_id = database.add_job_description(
                JobDescription(job_id=job_id, content="Migrated", source="manual")
            )

            assert database.get_job(job_id).source == "manual"
            assert database.get_job_description(description_id).source == "manual"
