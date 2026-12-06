import sqlite3
from unittest.mock import Mock

import pytest

import automation
from database import Database
from models import Job, JobDescription, ProcessingStatus, Resume
from ui.app import App
from ui import progress_dialog


@pytest.fixture
def db():
    database = Database.__new__(Database)
    database.conn = sqlite3.connect(":memory:")
    database.conn.row_factory = sqlite3.Row
    database.conn.execute("PRAGMA foreign_keys = ON")
    database._init_tables()
    yield database
    database.close()


def add_job(db, url="https://example.invalid/job"):
    job = Job(company="Synthetic", title="Engineer", url=url)
    job.id = db.add_job(job)
    return job


@pytest.mark.parametrize("content,error", [(None, "unavailable"), (" \n ", None)])
def test_failed_fetch_preserves_existing_description(db, monkeypatch, content, error):
    job = add_job(db)
    description = JobDescription(
        job_id=job.id, content="Already saved", updated_at="2000-01-01T00:00:00",
    )
    db.add_job_description(description)
    monkeypatch.setattr(automation, "scrape_job_description", lambda url, callback: callback(content, error))

    failed = automation.fetch_job_description(job, db)

    assert failed.fetch_status == "failed"
    assert failed.fetch_error
    assert db.get_job_description_by_job_id(job.id).content == "Already saved"
    assert db.get_all_job_descriptions()[job.id].content == "Already saved"
    assert db.get_job(job.id).processing_status == ProcessingStatus.DESCRIPTION_FAILED.value


def test_changed_url_fetch_does_not_reuse_or_overwrite_old_description(db, monkeypatch):
    job = add_job(db, "https://example.invalid/old")
    original_url = job.url
    db.add_job_description(JobDescription(
        job_id=job.id, content="Old description", source_url=original_url,
        fetch_status="success", updated_at="2000-01-01T00:00:00",
    ))
    job.url = "https://example.invalid/new"
    db.update_job(job)
    scrape = Mock(side_effect=lambda url, callback: callback(None, "new page unavailable"))
    monkeypatch.setattr(automation, "scrape_job_description", scrape)

    failed = automation.fetch_job_description(job, db)

    assert scrape.call_args.args[0] == job.url
    assert failed.fetch_status == "failed"
    assert db.get_job_description_by_job_id(job.id).source_url == original_url


def test_job_with_no_url_keeps_existing_description(db, monkeypatch):
    job = add_job(db, url="")
    db.add_job_description(JobDescription(job_id=job.id, content="Manual description"))
    scrape = Mock()
    monkeypatch.setattr(automation, "scrape_job_description", scrape)

    assert automation.fetch_job_description(job, db) is None
    scrape.assert_not_called()
    assert db.get_job_description_by_job_id(job.id).content == "Manual description"


def test_failed_analysis_persists_failed_state(db, monkeypatch):
    job = add_job(db)
    db.add_job_description(JobDescription(job_id=job.id, content="An existing description"))
    resume = Resume(file_name="resume.txt", file_path="", extracted_text="Synthetic text")
    monkeypatch.setattr(automation, "match_resume_to_job", Mock(side_effect=RuntimeError("analysis broke")))

    with pytest.raises(RuntimeError, match="analysis broke"):
        automation.analyze_job(job, db, resume)

    assert db.get_job(job.id).processing_status == ProcessingStatus.ANALYSIS_FAILED.value
    assert db.get_latest_match_result(job.id) is None


def test_analysis_batch_continues_after_failure(db, monkeypatch):
    jobs = [add_job(db), add_job(db)]
    analyze = Mock(side_effect=[RuntimeError("analysis broke"), object()])
    monkeypatch.setattr(automation, "analyze_job", analyze)
    dialog = Mock(is_cancelled=False)
    monkeypatch.setattr(progress_dialog, "ProgressDialog", Mock(return_value=dialog))

    def run_thread(*, target, daemon):
        return Mock(start=target)

    monkeypatch.setattr(progress_dialog.threading, "Thread", run_thread)
    monkeypatch.setattr("time.sleep", Mock())
    master = Mock()
    master.after.side_effect = lambda delay, callback: callback()
    done = Mock()

    progress_dialog.run_batch_analyze(master, db, jobs, Mock(), on_complete=done)

    assert analyze.call_count == 2
    done.assert_called_once_with(1, 1)
    dialog.finish.assert_called_once_with(1, 1, "analysis broke")


@pytest.mark.parametrize("has_default", [False, True])
def test_linkedin_import_starts_pipeline_with_optional_default_resume(db, monkeypatch, has_default):
    job = add_job(db)
    resume = Resume(file_name="resume.txt", file_path="", extracted_text="Synthetic text", is_default=True)
    if has_default:
        resume.id = db.add_resume(resume)
    start_processing = Mock()
    monkeypatch.setattr("ui.app.run_batch_import", start_processing, raising=False)
    app = Mock()
    app.db = db
    app.views = {"jobs": Mock()}

    App._on_linkedin_import(app, [job])

    app.views["jobs"]._refresh.assert_called_once()
    start_processing.assert_called_once()
    assert start_processing.call_args.args[:3] == (app, db, [job])
    chosen_resume = start_processing.call_args.args[3]
    assert (chosen_resume.id if chosen_resume else None) == resume.id


def test_lookup_finds_existing_linkedin_job_by_id(db):
    job = add_job(db, "https://www.linkedin.com/jobs/view/engineer-at-example-12345/?trackingId=test")
    assert db.get_job_by_url("https://www.linkedin.com/jobs/view/12345").id == job.id


def test_latest_description_when_timestamps_tie_uses_latest_id(db):
    job = add_job(db)
    for content in ["Old text", "Updated text"]:
        db.add_job_description(JobDescription(
            job_id=job.id, content=content, updated_at="2000-01-01T00:00:00",
        ))

    assert db.get_job_description_by_job_id(job.id).content == "Updated text"



@pytest.mark.parametrize("with_resume", [False, True])
def test_import_batch_fetches_each_job_and_only_analyzes_when_resume_exists(
    db, monkeypatch, with_resume,
):
    jobs = [add_job(db), add_job(db)]
    resume = Resume(file_name="resume.txt", file_path="", extracted_text="Synthetic text") if with_resume else None
    fetch = Mock(side_effect=[
        JobDescription(
            job_id=jobs[0].id, content="", fetch_status="failed",
            fetch_error="LinkedIn: Bitte erneut anmelden.",
        ),
        JobDescription(job_id=jobs[1].id, content="Fetched text", fetch_status="success"),
    ])
    analyze = Mock(return_value=object())
    monkeypatch.setattr(automation, "fetch_job_description", fetch)
    monkeypatch.setattr(automation, "analyze_job", analyze)
    dialog = Mock(is_cancelled=False)
    monkeypatch.setattr(progress_dialog, "ProgressDialog", Mock(return_value=dialog))

    def run_thread(*, target, daemon):
        return Mock(start=target)

    monkeypatch.setattr(progress_dialog.threading, "Thread", run_thread)
    monkeypatch.setattr("time.sleep", Mock())
    master = Mock()
    master.after.side_effect = lambda delay, callback: callback()
    done = Mock()

    progress_dialog.run_batch_import(master, db, jobs, resume, on_complete=done)

    assert [call.args[0] for call in fetch.call_args_list] == jobs
    if with_resume:
        analyze.assert_called_once_with(jobs[1], db, resume)
    else:
        analyze.assert_not_called()
    done.assert_called_once_with(1, 1)
    dialog.finish.assert_called_once_with(1, 1, "LinkedIn: Bitte erneut anmelden.")
