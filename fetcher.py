"""Compatibility interface for the synchronous job description fetcher."""
import logging

from scraper import fetch_job_description

logger = logging.getLogger(__name__)


class JobFetcher:
    def __init__(self, timeout: int = 30_000):
        self._timeout = timeout

    def fetch_description(self, url: str) -> str:
        if not url or not url.strip():
            return "错误：URL 为空"

        url = url.strip()
        try:
            return fetch_job_description(url, timeout=self._timeout)
        except Exception as exc:
            message = f"抓取失败 ({url}): {exc}"
            logger.error("%s", message)
            return message

    def close(self):
        """Resources are scoped to a single fetch and already closed."""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
