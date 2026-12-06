"""Tests for models.py."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models import Job, CoverLetter, JobDescription, JobStatus


class TestJob:
    def test_create_minimal(self):
        job = Job(company="Acme", title="Dev")
        assert job.company == "Acme"
        assert job.title == "Dev"
        assert job.id is None
        assert job.status == JobStatus.PENDING.value
        assert job.created_at is not None
        assert job.updated_at is not None

    def test_create_full(self):
        job = Job(
            company="Acme", title="Dev", id=1, url="https://acme.com",
            status=JobStatus.APPLIED.value, salary="100k", location="Berlin",
            applied_date="2026-01-01", notes="test",
            created_at="2026-01-01", updated_at="2026-01-02",
        )
        assert job.id == 1
        assert job.status == "已投递"

    def test_to_dict(self):
        job = Job(company="Acme", title="Dev")
        d = job.to_dict()
        assert isinstance(d, dict)
        assert d["company"] == "Acme"
        assert "id" in d
        assert "created_at" in d

    def test_from_dict(self):
        data = {
            "id": 5, "company": "Acme", "title": "Dev", "url": None,
            "status": "面试中", "salary": None, "location": None,
            "applied_date": None, "notes": None,
            "created_at": "2026-01-01", "updated_at": "2026-01-02",
        }
        job = Job.from_dict(data)
        assert job.id == 5
        assert job.status == "面试中"

    def test_from_dict_extra_keys_ignored(self):
        data = {"company": "Acme", "title": "Dev", "unknown_field": 42}
        job = Job.from_dict(data)
        assert job.company == "Acme"


class TestCoverLetter:
    def test_create(self):
        cl = CoverLetter(job_id=1, content="Dear hiring manager...")
        assert cl.job_id == 1
        assert cl.content == "Dear hiring manager..."
        assert cl.created_at is not None

    def test_to_dict_and_back(self):
        cl = CoverLetter(job_id=1, content="Hello")
        d = cl.to_dict()
        cl2 = CoverLetter.from_dict(d)
        assert cl2.job_id == 1
        assert cl2.content == "Hello"


class TestJobDescription:
    def test_create(self):
        jd = JobDescription(job_id=1, content="We need a Python dev", source_url="https://example.com")
        assert jd.job_id == 1
        assert jd.fetched_at is not None

    def test_to_dict_and_back(self):
        jd = JobDescription(job_id=1, content="desc", source_url="https://x.com")
        d = jd.to_dict()
        jd2 = JobDescription.from_dict(d)
        assert jd2.content == "desc"
        assert jd2.source_url == "https://x.com"


class TestJobStatus:
    def test_all_statuses(self):
        statuses = [
            "待投递", "已投递", "面试中", "已拒绝", "已offer", "已接受"
        ]
        for s in statuses:
            assert JobStatus(s).value == s
