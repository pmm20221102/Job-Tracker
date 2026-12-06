"""LinkedIn job search through the user's dedicated ego lite browser profile."""

import json
import logging
import re
from typing import Any, List
from urllib.parse import urlsplit

from ego_browser import EgoBrowser

logger = logging.getLogger(__name__)


def canonical_job_url(url: str) -> str:
    """Normalize LinkedIn job-view URLs when a stable numeric ID is present.

    URLs outside LinkedIn and LinkedIn URLs without a reliably identifiable
    job-view ID are returned byte-for-byte unchanged.
    """
    if not isinstance(url, str) or not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    hostname = (parts.hostname or "").lower()
    if hostname != "linkedin.com" and not hostname.endswith(".linkedin.com"):
        return url
    match = re.match(r"^/jobs/view/(?:[^/]+-)?(\d+)(?:/|$)", parts.path, re.IGNORECASE)
    if not match:
        return url
    return f"https://www.linkedin.com/jobs/view/{match.group(1)}/"


class LinkedInSearchResult:
    """A single LinkedIn job listing parsed from search results."""

    def __init__(self, company: str, title: str, url: str = "", location: str = "",
                 posted: str = "", description: str = ""):
        self.company = company
        self.title = title
        self.url = url
        self.location = location
        self.posted = posted
        self.description = description

    def __repr__(self):
        return f"LinkedInSearchResult(company={self.company!r}, title={self.title!r})"


class LinkedInSearcher:
    """Search LinkedIn through an injected or default EgoBrowser instance."""

    _SEARCH_IN_PAGE = r"""
async (page, {keyword, place, period, limit}) => {
    const homeInput = 'input[placeholder="Beschreiben Sie, welchen Job Sie suchen."]';
    const home = "css:" + homeInput;
    const placeButton = 'css:[role="button"][aria-label^="Standort"][aria-expanded]';
    const placeInput = 'loc=role:textbox[name="Standort"]';
    const wait = (predicate, arg, timeout = 10000) =>
        page.waitForFunction(predicate, arg, {timeout});
    let stage = "Jobs öffnen";
    try {
        await page.goto("https://www.linkedin.com/jobs/", {waitUntil: "domcontentloaded", timeout: 20000});
        stage = "Suchbegriff eingeben";
        await wait(selector => [...document.querySelectorAll(selector)]
            .some(input => input.getClientRects().length), homeInput, 12000);
        await page.fill(home, keyword);
        await page.press(home, "Enter");
        await wait(() => location.pathname.startsWith("/jobs/search"), undefined);
        await page.waitForSelector(placeButton, {state: "visible", timeout: 12000});

        let geoId = null;
        if (place) {
            stage = "Standort auswählen";
            await page.click(placeButton, {label: "Open jobs location filter"});
            await page.fill(placeInput, place);
            const suggestions = (wanted) => {
                const normalize = value => value.normalize("NFKC").trim().toLowerCase();
                const matching = [...document.querySelectorAll('a[href*="geoId="]')]
                    .filter(link => link.getClientRects().length &&
                        /LOCATION_(?:SUGGESTION|HISTORY|AUTOCOMPLETE)/.test(link.href))
                    .map(link => link.innerText.trim())
                    .filter(name => {
                        name = normalize(name);
                        const query = normalize(wanted);
                        return name === query || name.startsWith(query + ",");
                    });
                return matching.length ? [...new Set(matching)] : null;
            };
            let options;
            for (let attempt = 0; attempt < 30 && !options?.length; attempt++) {
                await new Promise(resolve => setTimeout(resolve, 250));
                options = await page.evaluate(suggestions, place);
            }
            if (!options?.length) throw new Error("Kein passender LinkedIn-Ort gefunden.");
            if (options?.length !== 1) {
                throw new Error("Mehrere passende Orte. Bitte Stadt und Region angeben.");
            }
            await page.click('loc=role:link[name=' + JSON.stringify(options[0]) + ']',
                {label: "Select matching LinkedIn location"});
            await wait(city => {
                const name = city.toLowerCase();
                return new URL(location.href).searchParams.has("geoId") &&
                    [...document.querySelectorAll('[aria-label^="Standort"]')].some(element => {
                        const label = element.getAttribute("aria-label").toLowerCase();
                        const prefix = "standort " + name;
                        return label === prefix || label.startsWith(prefix + " ") ||
                            label.startsWith(prefix + ",");
                    });
            }, options[0].split(",")[0]);
            geoId = await page.evaluate(() => new URL(location.href).searchParams.get("geoId"));
        }

        stage = "Veröffentlichungsdatum anwenden";
        const periods = {
            r2592000: "Letzter Monat",
            r604800: "Letzte Woche",
            r86400: "Vergangene 24 Stunden",
            "": "Veröffentlichungsdatum"
        };
        const target = periods[period];
        if (!target) throw new Error("Unbekannter Zeitraum.");
        const current = await page.evaluate(() => new URL(location.href).searchParams.get("f_TPR") || "");
        if (current !== period) {
            const currentLabel = "Filtern nach: " + (periods[current] || periods[""]);
            const key = await page.evaluate(label => [...document.querySelectorAll('[aria-label^="Filtern nach:"]')]
                .find(element => element.getClientRects().length &&
                    element.getAttribute("aria-label").replace(/\s+/g, " ") === label)
                ?.closest('[role="button"][aria-expanded]')?.getAttribute("componentkey"),
                currentLabel);
            if (!key) throw new Error("Datumsfilter wurde auf der Seite nicht gefunden.");
            await page.click('css:[role="button"][aria-expanded][componentkey=' +
                JSON.stringify(key) + ']', {label: "Open publication date filter"});
            if (period) {
                const choice = 'text=' + target;
                await page.waitForSelector(choice, {state: "visible", timeout: 8000});
                await page.click(choice, {label: "Select requested publication date"});
            } else {
                await page.click('loc=role:button[name="Zurücksetzen"]',
                    {label: "Clear publication date filter"});
            }
            await page.click('loc=role:link[name="Ergebnisse einblenden"]',
                {label: "Apply publication date filter"});
        }
        const applied = ({period, target, geoId}) => {
            const params = new URL(location.href).searchParams;
            return (params.get("f_TPR") || "") === period &&
                (!geoId || params.get("geoId") === geoId) &&
                [...document.querySelectorAll('[aria-label]')]
                .some(element => element.getClientRects().length &&
                    element.getAttribute("aria-label").replace(/\s+/g, " ") === "Filtern nach: " + target);
        };
        const filters = {period, target, geoId};
        await wait(applied, filters, 15000);

        stage = "Suchergebnisse lesen";
        const cards = '[role="button"][componentkey^="job-card-component-ref-"]';
        const empty = '.jobs-search-no-results-banner, .jobs-search-no-results, [data-test-job-search-no-results]';
        const classic = '.jobs-search-results__list-item a[href*="/jobs/view/"], ' +
            '[data-occludable-job-id] a[href*="/jobs/view/"]';
        const read = ({cards, empty, classic}) => {
            const jobs = [...document.querySelectorAll(cards)].map(card => {
                const id = card.getAttribute("componentkey").match(/(\d+)$/)?.[1];
                const fields = [...card.querySelectorAll("p")];
                const title = card.querySelector('[aria-label^="Diesen Job verwerfen:"]')
                    ?.getAttribute("aria-label").replace(/^Diesen Job verwerfen:\s*/, "") ||
                    fields[0]?.innerText.trim().split("\n").pop().trim();
                return {
                    title, company: fields[1]?.innerText.trim(),
                    location: fields[2]?.innerText.trim(),
                    posted: card.querySelector("time")?.innerText.trim(),
                    url: id && "https://www.linkedin.com/jobs/view/" + id + "/"
                };
            });
            for (const link of document.querySelectorAll(classic)) {
                const card = link.closest(".jobs-search-results__list-item, [data-occludable-job-id]");
                jobs.push({
                    title: link.querySelector('[aria-hidden="true"]')?.textContent.trim() || link.innerText.trim(),
                    company: card?.querySelector(".artdeco-entity-lockup__subtitle")?.innerText.trim(),
                    location: card?.querySelector(".artdeco-entity-lockup__caption")?.innerText.trim(),
                    posted: card?.querySelector("time")?.innerText.trim(),
                    url: link.href.split("?")[0]
                });
            }
            const noResults = Boolean(document.querySelector(empty)) ||
                /keine ergebnisse gefunden|keine passenden jobs|no results found|no matching jobs/i
                    .test(document.querySelector("main")?.innerText || "");
            return {jobs, noResults};
        };
        const selectors = {cards, empty, classic};
        await wait(({cards, empty, classic}) =>
            Boolean(document.querySelector([cards, empty, classic].join(","))) ||
                /keine ergebnisse gefunden|keine passenden jobs|no results found|no matching jobs/i
                    .test(document.querySelector("main")?.innerText || ""),
            selectors, 15000);

        const jobs = new Map();
        const nextPage = 'button[data-testid="pagination-controls-next-button-visible"]:not(:disabled)';
        for (let stalled = 0; stalled < 3 && jobs.size < limit;) {
            const before = jobs.size;
            const batch = await page.evaluate(read, selectors);
            for (const job of batch.jobs) {
                if (job.url && job.title) jobs.set(job.url, job);
                if (jobs.size === limit) break;
            }
            if (jobs.size === limit || batch.noResults) break;
            stalled = jobs.size === before ? stalled + 1 : 0;
            if (stalled === 3) break;
            const previous = batch.jobs.map(job => job.url?.match(/(\d+)\/?$/)?.[1]);
            if (batch.jobs.length && await page.evaluate(selector => {
                const button = [...document.querySelectorAll(selector)]
                    .find(element => element.getClientRects().length);
                // LinkedIn's compact layout can cover this control with an overlay.
                button?.click();
                return Boolean(button);
            }, nextPage)) {
                await wait(({cards, classic, previous}) =>
                    [...document.querySelectorAll(cards + "," + classic)].some(card => {
                        const id = (card.getAttribute("componentkey") ||
                            card.href?.split("?")[0])?.match(/(\d+)\/?$/)?.[1];
                        return id && !previous.includes(id);
                    }), {cards, classic, previous});
                await wait(applied, filters);
                continue;
            }
            const moved = await page.evaluate(({cards, classic}) => {
                const card = [...document.querySelectorAll(cards + "," + classic)].at(-1);
                if (!card) return false;
                const container = card.closest('[componentkey="SearchResultsMainContent"], .jobs-search-results-list');
                if (!container) return false;
                const next = Math.min(container.scrollTop + Math.max(container.clientHeight * 0.85, 100),
                    container.scrollHeight - container.clientHeight);
                if (next === container.scrollTop) return false;
                container.scrollTop = next;
                return true;
            }, selectors);
            if (!moved && stalled && !jobs.size) break;
            await new Promise(resolve => setTimeout(resolve, moved ? 150 : 600));
        }
        const {noResults} = await page.evaluate(read, selectors);
        return {recognized: jobs.size > 0 || noResults, jobs: [...jobs.values()]};
    } catch (error) {
        throw new Error(stage + ": " + error.message);
    }
}
"""

    def __init__(self, browser=None):
        self.browser = browser if browser is not None else EgoBrowser()


    @staticmethod
    def _decode_search_result(value: Any) -> tuple[list[dict], bool]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise RuntimeError("LinkedIn search returned invalid job data") from exc
        # A plain list is accepted for simple injected browsers and older mocks.
        if isinstance(value, list):
            jobs, recognized = value, True
        elif isinstance(value, dict) and isinstance(value.get("jobs"), list):
            jobs, recognized = value["jobs"], value.get("recognized") is True
        else:
            raise RuntimeError("LinkedIn search returned an unexpected result")
        if any(not isinstance(job, dict) for job in jobs):
            raise RuntimeError("LinkedIn search returned malformed job data")
        return jobs, recognized

    def search(self, query: str, location: str = "", max_results: int = 50,
               time_filter: str = "r2592000") -> List[LinkedInSearchResult]:
        """Collect filtered search pages, propagating browser and login errors."""
        if max_results <= 0:
            return []

        value = self.browser.run_linkedin_task(
            self._SEARCH_IN_PAGE,
            {"keyword": query.strip(), "place": location.strip(),
             "period": time_filter, "limit": max_results},
            timeout=100,
        )
        jobs, recognized = self._decode_search_result(value)
        if not recognized:
            raise RuntimeError("Could not recognize LinkedIn search results page")

        results: List[LinkedInSearchResult] = []
        seen_urls = set()
        for job in jobs:
            title = str(job.get("title") or "").strip()
            raw_url = str(job.get("url") or "").strip()
            if not title or not raw_url:
                continue
            url = canonical_job_url(raw_url)
            if url in seen_urls:
                continue
            seen_urls.add(url)
            results.append(LinkedInSearchResult(
                company=str(job.get("company") or "Unknown").strip(),
                title=title,
                url=url,
                location=str(job.get("location") or "").strip(),
                posted=str(job.get("posted") or "").strip(),
            ))
            if len(results) >= max_results:
                break
        return results

    def _parse_snapshot(self, snapshot: Any) -> List[LinkedInSearchResult]:
        """Parse LinkedIn search results from accessibility tree snapshot.

        The snapshot is a text-based accessibility tree (string), NOT a dict.
        Format example:
            - link "Job Title" [eXX]:
              - /url: /jobs/view/xxxxx/
            - text: Company Name
            - listitem: Location
        """
        if isinstance(snapshot, dict):
            text = snapshot.get("snapshot", "")
        elif isinstance(snapshot, str):
            text = snapshot
        else:
            return []

        results = []
        lines = text.split("\n")

        # Debug: log snapshot size
        logger.info("Snapshot: %d lines, %d chars", len(lines), len(text))

        i = 0
        while i < len(lines):
            line = lines[i]
            # Look for: - link "Title" [eXX]:
            if '- link "' in line and "[e" in line:
                # Extract title from: - link "Job Title" [eXX]:
                title_match = re.search(r'link\s+"([^"]+)"', line)
                if not title_match:
                    i += 1
                    continue
                title = title_match.group(1)

                # Look for /jobs/view/ within next 5 lines (not just next line)
                url = ""
                for j in range(i + 1, min(len(lines), i + 6)):
                    if "/jobs/view/" in lines[j]:
                        url_line = lines[j]
                        if "/url:" in url_line:
                            url_path = url_line.split("/url:", 1)[1].strip()
                        else:
                            # Try to extract URL directly
                            url_match = re.search(r'(/jobs/view/[^/\s]+)', url_line)
                            url_path = url_match.group(1) if url_match else ""
                        url = url_path if url_path.startswith("http") else f"https://www.linkedin.com{url_path}" if url_path else ""
                        break

                if not url:
                    # Also check if URL is on same line as link
                    if "/jobs/view/" in line:
                        url_match = re.search(r'(/jobs/view/[^/\s]+)', line)
                        if url_match:
                            url = f"https://www.linkedin.com{url_match.group(1)}"

                # Extract company name - look forward for text: lines
                company = ""
                for j in range(i + 1, min(len(lines), i + 8)):
                    nxt = lines[j].strip()
                    if nxt.startswith("- text:") and "Logo" not in nxt:
                        company = nxt.split("- text:", 1)[1].strip()
                        break

                # Fallback: look backward
                if not company:
                    for j in range(i - 1, max(0, i - 5), -1):
                        prev = lines[j].strip()
                        if prev.startswith(("- list:", "- listitem:")):
                            break
                        if prev.startswith("- text:") and "Logo" not in prev and "/jobs/view/" not in prev:
                            company = prev.split("- text:", 1)[1].strip()
                            break

                # Look forward for location
                location = ""
                posted = ""
                for j in range(i + 1, min(len(lines), i + 10)):
                    next_line = lines[j].strip()
                    if next_line.startswith("- listitem:") and "/url:" not in next_line:
                        loc_text = next_line.split("- listitem:", 1)[1].strip()
                        if re.search(r"\d+\s+\w+\s+ago|Stunden|Tagen|Wochen|Monaten|posted|días|semanas|meses", loc_text, re.IGNORECASE):
                            posted = loc_text
                        elif not location:
                            location = loc_text

                if title:
                    results.append(LinkedInSearchResult(
                        company=company or "Unknown",
                        title=title,
                        url=url,
                        location=location,
                        posted=posted,
                    ))

            i += 1

        logger.info("Parsed %d results from snapshot", len(results))
        return results


    def _extract_description_from_snapshot(self, snapshot: Any) -> str:
        """Extract job description text from a detail page snapshot."""
        if isinstance(snapshot, dict):
            text = snapshot.get("snapshot", "")
        elif isinstance(snapshot, str):
            text = snapshot
        else:
            return "No description found"

        lines = text.split("\n")
        description_parts = []

        # Track section state for better extraction
        in_description_section = False
        description_started = False

        for i, line in enumerate(lines):
            stripped = line.strip()

            # Skip navigation, buttons, links at the top
            if stripped.startswith(("- button", "- link [e", "- banner", "- navigation", "- img")):
                continue

            # Skip common header elements
            if any(skip in stripped.lower() for skip in [
                "sign in", "log in", "join now", "linkedin",
                "search", "jobs", "companies", "salaries",
            ]):
                continue

            # Detect description section start
            if any(marker in stripped.lower() for marker in [
                "description", "about the job", "about the role",
                "what you'll do", "responsibilities", "requirements",
                "stellenbeschreibung", "aufgaben", "anforderungen",
            ]):
                in_description_section = True
                description_started = True
                continue

            # Extract text content
            if stripped.startswith("- text:"):
                content = stripped.split("- text:", 1)[1].strip()
                # Skip very short or navigation-like text
                if len(content) > 15 and not content.startswith(("http", "www.", "Apply")):
                    description_parts.append(content)
                    in_description_section = True

            elif stripped.startswith("- heading"):
                content = stripped.split("- heading", 1)[1].strip()
                # Remove level info
                content = re.sub(r'\s*\[level\d+\]', '', content).strip('" ')
                if content and len(content) > 3:
                    # Skip navigation headings
                    if not any(skip in content.lower() for skip in [
                        "similar", "related", "people also viewed",
                    ]):
                        description_parts.append(f"\n{content}\n")
                        in_description_section = True

            elif stripped.startswith("- listitem:") and "/url:" not in stripped:
                content = stripped.split("- listitem:", 1)[1].strip()
                if len(content) > 5 and in_description_section:
                    description_parts.append(f"• {content}")

            # Stop if we hit footer-like content
            if any(stop in stripped.lower() for stop in [
                "similar jobs", "people also viewed", "easy apply",
                "sign in to apply", "save", "share", "report",
            ]):
                break

        result = "\n".join(description_parts) if description_parts else "No description found"

        # Clean up the result
        result = re.sub(r'\n{3,}', '\n\n', result)
        return result.strip()
