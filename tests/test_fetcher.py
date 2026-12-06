"""Compatibility tests for the synchronous job description fetcher."""
from unittest.mock import patch

import pytest

from fetcher import JobFetcher


def test_fetch_description_forwards_normalized_url_and_timeout():
    with patch("fetcher.fetch_job_description", return_value="Position description") as fetch:
        with JobFetcher(timeout=1200) as browser:
            assert browser.fetch_description(" https://example.test/jobs/123 ") == "Position description"
    fetch.assert_called_once_with("https://example.test/jobs/123", timeout=1200)


@pytest.mark.parametrize("url", ["", "  "])
def test_fetch_description_rejects_empty_url(url):
    with patch("fetcher.fetch_job_description") as fetch:
        assert JobFetcher().fetch_description(url) == "错误：URL 为空"
    fetch.assert_not_called()


def test_fetch_description_reports_fetch_failures_as_text():
    with patch("fetcher.fetch_job_description", side_effect=ValueError("HTTP 404")):
        result = JobFetcher().fetch_description("https://example.test/jobs/123")
    assert result.startswith("抓取失败")
    assert "HTTP 404" in result
