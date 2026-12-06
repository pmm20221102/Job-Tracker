import json
import subprocess
from unittest.mock import Mock, patch

import pytest

from ego_browser import EgoBrowser, EgoBrowserError, LinkedInLoginRequired
from scraper import _EXTRACT_DESCRIPTION, fetch_job_description
from ui.linkedin_search import LinkedInSearchView


def cli_result(payload):
    return subprocess.CompletedProcess(
        [], 0, "JOBTRACKER_RESULT " + json.dumps(payload) + "\n", ""
    )


def test_linkedin_rule_uses_ego_not_playwright():
    url = "https://www.linkedin.com/jobs/view/123"
    with patch("scraper.EgoBrowser") as factory:
        factory.return_value.inspect.return_value = "Build and test Python applications."
        assert fetch_job_description(url) == "Build and test Python applications."
        assert factory.return_value.inspect.call_args.args[0] == url


def test_linkedin_rejects_empty_description():
    with patch("scraper.EgoBrowser") as factory:
        factory.return_value.inspect.return_value = ""
        with pytest.raises(ValueError, match="Stellenbeschreibung"):
            fetch_job_description("https://www.linkedin.com/jobs/view/123")


def test_linkedin_extractor_handles_localized_description_heading():
    assert "details zum jobangebot" in _EXTRACT_DESCRIPTION.lower()
    assert "nextelementsibling" in _EXTRACT_DESCRIPTION.lower()


def test_external_http_error_is_not_read_as_description():
    with patch("playwright.sync_api.sync_playwright") as launch:
        page = launch.return_value.__enter__.return_value.chromium.launch.return_value.new_page.return_value
        page.goto.return_value.status = 404
        with pytest.raises(ValueError, match="HTTP 404"):
            fetch_job_description("https://jobs.example.test/123")
        page.query_selector.assert_not_called()


def test_linkedin_inspection_passes_script_via_stdin_and_reads_marked_result():
    browser = EgoBrowser(executable="ego-browser.exe")
    with patch("ego_browser.subprocess.run", return_value=cli_result({"value": ["job"]})) as run:
        assert browser.inspect("https://www.linkedin.com/jobs/view/123", "[]") == ["job"]
    assert run.call_args.args[0] == ["ego-browser.exe", "nodejs"]
    script = run.call_args.kwargs["input"]
    assert "profileId" in script and "finally" in script and "task.finish" in script


def test_linkedin_selector_timeout_is_ignored_on_valid_page():
    browser = EgoBrowser(executable="ego-browser.exe")
    with patch("ego_browser.subprocess.run", return_value=cli_result({"value": "text"})) as run:
        browser.inspect(
            "https://www.linkedin.com/jobs/view/123",
            "() => 'text'",
            selector="#job-details",
        )
    script = run.call_args.kwargs["input"]
    assert 'if (await page.evaluate(state) !== "OK") {' in script


def test_linkedin_task_keeps_stage_error_and_uses_one_space():
    browser = EgoBrowser(executable="ego-browser.exe")
    response = cli_result({"code": "WORKFLOW_ERROR", "message": "Standort: no match"})
    with patch("ego_browser.subprocess.run", return_value=response) as run:
        with pytest.raises(EgoBrowserError, match="Standort: no match"):
            browser.run_linkedin_task("async () => []", {"place": "Karlsruhe"}, timeout=100)
    run.assert_called_once()
    script = run.call_args.kwargs["input"]
    assert script.count("await taskSpace(") == 1
    assert "task.finish({keep: []})" in script
    assert run.call_args.kwargs["timeout"] == 100


def test_linkedin_login_requires_manual_action():
    browser = EgoBrowser(executable="ego-browser.exe")
    with patch("ego_browser.subprocess.run", return_value=cli_result({"code": "LOGIN_REQUIRED"})):
        with pytest.raises(LinkedInLoginRequired, match="LinkedIn"):
            browser.inspect("https://www.linkedin.com/jobs/view/123", "[]")


def test_login_opens_visible_page_and_hands_it_to_user():
    browser = EgoBrowser(executable="ego-browser.exe")
    with patch("ego_browser.subprocess.run", return_value=cli_result({"value": True})) as run:
        browser.open_linkedin_login()
    script = run.call_args.kwargs["input"]
    assert "/login" in script and "task.handOff()" in script
    assert "task.finish" not in script.split("await task.handOff();", 1)[1]


def test_ego_rejects_non_linkedin_urls_before_invoking_cli():
    browser = EgoBrowser(executable="ego-browser.exe")
    with patch("ego_browser.subprocess.run") as run:
        with pytest.raises(EgoBrowserError):
            browser.inspect("https://linkedin.com.example.test/jobs", "[]")
    run.assert_not_called()


def test_missing_dedicated_profile_has_actionable_error():
    browser = EgoBrowser(executable="ego-browser.exe")
    result = subprocess.CompletedProcess(
        [], 0, "", 'JOBTRACKER_RESULT {"code":"MISSING_PROFILE"}\n'
    )
    with patch("ego_browser.subprocess.run", return_value=result):
        with pytest.raises(EgoBrowserError, match="JobTracker"):
            browser.open_linkedin_login()


def test_desktop_search_calls_browser_backed_searcher():
    view = Mock()
    with patch("ui.linkedin_search.LinkedInSearcher") as factory:
        rows = factory.return_value.search.return_value
        LinkedInSearchView._search_thread(view, "Python", "Berlin", 25, "r604800")
    factory.return_value.search.assert_called_once_with(
        "Python", "Berlin", max_results=25, time_filter="r604800",
    )
    view.after.assert_called_once_with(0, view._on_search_done, rows, None)
