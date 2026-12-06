"""Read job descriptions without saving empty pages or unrelated page content."""
import json
import threading
from typing import Callable
from urllib.parse import urlsplit

from ego_browser import EgoBrowser, is_linkedin_url


_LINKEDIN_SELECTORS = (
    "#job-details, .jobs-description__content, .jobs-box__html-content, "
    ".jobs-description-content__text, .show-more-less-html__markup"
)
_JOB_SELECTORS = (
    'div.job-description, div.jobdescription, div.description, #job-description, '
    'div.jobPosting, section.job-description, [data-testid="jobDescription"], '
    '[itemprop="description"], div.job-body, div.job-detail'
)
_EXTRACT_DESCRIPTION = """
(selectors) => {
    if (/\\/(login|sign-?in|authwall|checkpoint)(\\/|$)/i.test(location.pathname)
        || document.querySelector('input[type="password"]:not([hidden])')) return "";
    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
        let items;
        try {
            items = [JSON.parse(script.textContent)].flat();
        } catch {
            continue;
        }
        for (const item of items) {
            for (const node of [item, ...(Array.isArray(item?.["@graph"]) ? item["@graph"] : [])]) {
                if (![node?.["@type"]].flat().includes("JobPosting") || typeof node.description !== "string") {
                    continue;
                }
                const body = new DOMParser().parseFromString(node.description, "text/html").body;
                body.querySelectorAll("br, p, div, li, h1, h2, h3").forEach(element => element.after("\\n"));
                const text = body.textContent?.trim();
                if (text) return text;
            }
        }
    }
    const descriptionHeading = /^(details zum jobangebot|about the job|job description|stellenbeschreibung|descripción del puesto|descripción del empleo|à propos de l.?offre|détails du poste|descrizione del lavoro|informazioni sull.?offerta di lavoro)$/i;
    const heading = [...document.querySelectorAll("h1,h2,h3,h4,div")]
        .find((element) => descriptionHeading.test((element.textContent || "").trim()));
    if (heading) {
        const description = heading.nextElementSibling?.innerText?.trim();
        if (description) return description;
    }
    for (const section of document.querySelectorAll(selectors)) {
        if (section.innerText?.trim()) return section.innerText.trim();
    }
    return "";
}
"""


def fetch_job_description(url: str, timeout: int = 30_000) -> str:
    """Fetch LinkedIn with its signed-in ego lite Profile and other sites with Chromium."""
    url = url.strip()
    parsed = urlsplit(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Bitte eine gültige HTTP- oder HTTPS-Stellen-URL eingeben.")

    if is_linkedin_url(url):
        expression = f"({_EXTRACT_DESCRIPTION})({json.dumps(_LINKEDIN_SELECTORS)})"
        content = EgoBrowser().inspect(url, expression, selector=_LINKEDIN_SELECTORS)
    else:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                response = page.goto(url, timeout=timeout, wait_until="domcontentloaded")
                if response is None:
                    raise ValueError("Die Stelle hat keine HTTP-Antwort geliefert.")
                if response.status >= 400:
                    raise ValueError(f"Stellenbeschreibung konnte nicht geladen werden (HTTP {response.status}).")
                try:
                    page.wait_for_function(_EXTRACT_DESCRIPTION, arg=_JOB_SELECTORS, timeout=min(timeout, 5000))
                except PlaywrightTimeout:
                    pass
                content = page.evaluate(_EXTRACT_DESCRIPTION, _JOB_SELECTORS)
            finally:
                browser.close()

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Keine Stellenbeschreibung auf der angeforderten Seite gefunden.")
    return content.strip()[:10_000]


def scrape_job_description(
    url: str, callback: Callable[[str | None, str | None], None]
) -> threading.Thread:
    """Read the description in a background thread and report the result once."""
    def worker():
        try:
            content = fetch_job_description(url)
        except Exception as exc:
            callback(None, str(exc))
        else:
            callback(content, None)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread
