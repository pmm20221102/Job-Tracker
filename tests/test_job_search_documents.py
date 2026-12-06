import pytest

from database import Database
from models import Job, JobDescription


@pytest.fixture
def db(tmp_path):
    with Database(str(tmp_path / "jobs.db")) as database:
        yield database


def test_search_documents_reflect_job_and_description_changes(db):
    job = Job(title="Data Engineer", company="Acme")
    job.id = db.create_job(job)

    [document] = db.get_job_search_documents()
    assert (document.job_id, document.title, document.company, document.location) == (
        job.id, "Data Engineer", "Acme", "",
    )
    assert (document.description, document.requirements) == ("", "")

    job.title = "Analytics Engineer"
    job.location = "Berlin"
    db.update_job(job)
    description = JobDescription(
        job_id=job.id, content="Own the warehouse", source="manual",
        structured_requirements_json='{"skills": ["SQL"]}',
    )
    description.id = db.save_job_description(description)

    [document] = db.get_job_search_documents()
    assert (document.title, document.location) == ("Analytics Engineer", "Berlin")
    assert document.description == "Own the warehouse"
    assert document.requirements == '{"skills": ["SQL"]}'

    description.content = "Build data pipelines"
    db.save_job_description(description)
    assert db.get_job_search_documents()[0].description == "Build data pipelines"

    db.delete_job_description(description.id)
    assert db.get_job_search_documents()[0].description == ""
    db.delete_job(job.id)
    assert db.get_job_search_documents() == []


def test_search_documents_pick_latest_valid_description_per_job(db):
    first_id = db.add_job(Job(title="Developer", company="Acme"))
    second_id = db.add_job(Job(title="Designer", company="Acme"))
    for content, updated_at, status in (
        ("Old description", "2026-01-01", "success"),
        ("Earlier insertion", "2026-01-02", "success"),
        ("Current description", "2026-01-02", None),
        (" \t\r\n ", "2026-01-03", "success"),
        ("Failed scrape text", "2026-01-04", "failed"),
        ("Timed out scrape text", "2026-01-05", "timeout"),
    ):
        db.add_job_description(JobDescription(
            job_id=first_id, content=content, updated_at=updated_at, fetch_status=status,
        ))
    db.add_job_description(JobDescription(job_id=second_id, content="Second job"))

    assert {doc.job_id: doc.description for doc in db.get_job_search_documents()} == {
        first_id: "Current description",
        second_id: "Second job",
    }


def test_search_documents_follow_current_url_and_keep_unlinked_body(db):
    job = Job(title="Developer", company="Acme", url="https://example.com/old")
    job.id = db.add_job(job)
    legacy_id = db.add_job_description(JobDescription(
        job_id=job.id, content="Unlinked description", source="manual",
        updated_at="2026-01-01",
    ))
    db.add_job_description(JobDescription(
        job_id=job.id, content="Old URL description", source_url=job.url,
        structured_requirements_json='{"skills": ["COBOL"]}',
        updated_at="2026-01-02", fetch_status="success",
    ))
    assert db.get_job_search_documents()[0].description == "Old URL description"

    job.url = "https://example.com/new"
    db.update_job(job)
    [document] = db.get_job_search_documents()
    assert (document.description, document.requirements) == ("Unlinked description", "")

    db.delete_job_description(legacy_id)
    [document] = db.get_job_search_documents()
    assert (document.description, document.requirements) == ("", "")

    db.add_job_description(JobDescription(
        job_id=job.id, content="Current URL description", source_url=job.url,
        fetch_status="success",
    ))
    assert db.get_job_search_documents()[0].description == "Current URL description"


def test_search_embedding_cache_follows_job_deletion(db):
    job_id = db.add_job(Job(title="Developer", company="Acme"))
    db.conn.execute(
        "INSERT INTO job_search_embeddings VALUES (?, ?, ?, ?)",
        (job_id, "model", "fingerprint", "[1.0]"),
    )
    db.conn.commit()

    db.delete_job(job_id)
    assert db.conn.execute("SELECT COUNT(*) FROM job_search_embeddings").fetchone()[0] == 0
