"""Tests for linkedin_searcher.py - LinkedIn job search backend."""

import pytest
from linkedin_searcher import LinkedInSearcher, LinkedInSearchResult, canonical_job_url

from ego_browser import LinkedInLoginRequired

# ---- Fixtures ----

# Camoufox text-based snapshot format (actual format from the API)
SAMPLE_SEARCH_SNAPSHOT = """- region "Toast Message":
  - heading "Insgesamt 0 Mitteilungen" [level=2]
- main:
  - text: Python developer in Berlin 468 Treffer
  - list:
    - listitem:
      - img "Logo von TechCorp"
      - link "Senior Python Developer" [e24]:
        - /url: /jobs/view/12345/
        - strong: Senior Python Developer
      - text: TechCorp
      - list:
        - listitem: Berlin, Germany (Hybrid)
    - listitem:
      - img "Logo von StartupXYZ"
      - link "Backend Engineer" [e27]:
        - /url: /jobs/view/67890/
        - strong: Backend Engineer
      - text: StartupXYZ
      - list:
        - listitem: Munich, Germany (Remote)
    - listitem:
      - img "Logo von DataCorp"
      - link "Data Scientist" [e30]:
        - /url: /jobs/view/11111/
        - strong: Data Scientist
      - text: DataCorp
      - list:
        - listitem: Hamburg, Germany
"""

SAMPLE_DETAIL_SNAPSHOT = """- main:
  - heading "Senior Python Developer" [level=1]
  - text: TechCorp
  - text: Berlin, Germany
  - heading "About the job" [level=2]
  - text: We are looking for an experienced Python developer with 5+ years of experience.
  - text: Requirements: Python, Django, PostgreSQL, Docker
  - text: Benefits: Remote work, health insurance, stock options
  - heading "Requirements" [level=2]
  - text: - 5+ years Python experience
  - text: - Strong SQL skills
"""



# ---- LinkedInSearchResult tests ----

class TestLinkedInSearchResult:
    def test_init(self):
        r = LinkedInSearchResult(company="TechCorp", title="Python Dev")
        assert r.company == "TechCorp"
        assert r.title == "Python Dev"
        assert r.url == ""

    def test_repr(self):
        r = LinkedInSearchResult(company="TechCorp", title="Python Dev")
        assert "TechCorp" in repr(r)
        assert "Python Dev" in repr(r)


# ---- Parsing tests ----

class TestParsing:
    def test_parse_snapshot_finds_jobs(self):
        """Should find job listings from text-based snapshot."""
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": SAMPLE_SEARCH_SNAPSHOT})
        assert len(results) == 3

    def test_parse_snapshot_extracts_title(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": SAMPLE_SEARCH_SNAPSHOT})
        assert results[0].title == "Senior Python Developer"
        assert results[1].title == "Backend Engineer"
        assert results[2].title == "Data Scientist"

    def test_parse_snapshot_extracts_company(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": SAMPLE_SEARCH_SNAPSHOT})
        assert results[0].company == "TechCorp"
        assert results[1].company == "StartupXYZ"

    def test_parse_snapshot_extracts_url(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": SAMPLE_SEARCH_SNAPSHOT})
        assert "/jobs/view/12345/" in results[0].url
        assert "linkedin.com" in results[0].url

    def test_parse_snapshot_extracts_location(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": SAMPLE_SEARCH_SNAPSHOT})
        assert "Berlin" in results[0].location
        assert "Munich" in results[1].location

    def test_parse_snapshot_empty(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot({"snapshot": "no jobs here"})
        assert results == []

    def test_parse_snapshot_string_input(self):
        s = LinkedInSearcher()
        results = s._parse_snapshot(SAMPLE_SEARCH_SNAPSHOT)
        assert len(results) == 3

    def test_extract_description(self):
        s = LinkedInSearcher()
        desc = s._extract_description_from_snapshot({"snapshot": SAMPLE_DETAIL_SNAPSHOT})
        assert "Python" in desc
        assert "5+ years" in desc

    def test_extract_description_empty(self):
        s = LinkedInSearcher()
        desc = s._extract_description_from_snapshot({"snapshot": ""})
        assert "No description" in desc



# ---- Ego browser search regressions ----



class FakeEgoBrowser:
    def __init__(self, pages=None, error=None):
        self.pages = list(pages or [])
        self.error = error
        self.calls = []

    def run_linkedin_task(self, workflow, inputs, *, timeout):
        self.calls.append((workflow, inputs, timeout))
        if self.error:
            raise self.error
        value = self.pages.pop(0) if self.pages else []
        if isinstance(value, BaseException):
            raise value
        return value


def test_search_passes_user_filters_to_a_single_browser_workflow():
    browser = FakeEgoBrowser([[]])
    searcher = LinkedInSearcher(browser=browser)

    searcher.search("C++ engineer & analyst", "Berlin & Brandenburg", max_results=25,
                    time_filter="r604800")

    assert len(browser.calls) == 1
    script, inputs, _ = browser.calls[0]
    assert inputs == {
        "keyword": "C++ engineer & analyst", "place": "Berlin & Brandenburg",
        "period": "r604800", "limit": 25,
    }
    assert "page.fill" in script and "page.click" in script
    assert "/jobs/search/?" not in script


def test_search_deduplicates_canonical_job_urls():
    browser = FakeEgoBrowser([[
            {"company": "A", "title": "Engineer", "url": "https://www.linkedin.com/jobs/view/101/?trackingId=x"},
            {"company": "B", "title": "Designer", "url": "https://www.linkedin.com/jobs/view/102/"},
            {"company": "A", "title": "Engineer", "url": "https://de.linkedin.com/jobs/view/101/?refId=y"},
            {"company": "C", "title": "Researcher", "url": "https://www.linkedin.com/jobs/view/103?trk=z"},
        ]])

    results = LinkedInSearcher(browser=browser).search("engineer", "Berlin", max_results=30)

    assert [r.url for r in results] == [
        "https://www.linkedin.com/jobs/view/101/",
        "https://www.linkedin.com/jobs/view/102/",
        "https://www.linkedin.com/jobs/view/103/",
    ]
    assert len(browser.calls) == 1


def test_search_propagates_login_challenge_instead_of_returning_empty_results():
    browser = FakeEgoBrowser(error=LinkedInLoginRequired("sign in required"))

    with pytest.raises(LinkedInLoginRequired):
        LinkedInSearcher(browser=browser).search("engineer", max_results=25)


def test_canonical_job_url_only_normalizes_reliable_linkedin_job_ids():
    assert canonical_job_url("https://de.linkedin.com/jobs/view/123?trackingId=x#details") == \
        "https://www.linkedin.com/jobs/view/123/"
    third_party = "https://jobs.example/jobs/view/123?tenant=acme"
    unknown_linkedin = "https://www.linkedin.com/jobs/search/?keywords=python"
    assert canonical_job_url(third_party) == third_party
    assert canonical_job_url(unknown_linkedin) == unknown_linkedin

def test_search_treats_recognized_empty_results_as_empty():
    browser = FakeEgoBrowser([{"recognized": True, "jobs": []}])

    assert LinkedInSearcher(browser=browser).search("unlikely phrase", max_results=25) == []


def test_search_reports_unrecognized_page_instead_of_faking_empty_results():
    browser = FakeEgoBrowser([{"recognized": False, "jobs": []}])

    with pytest.raises(RuntimeError, match="recognize"):
        LinkedInSearcher(browser=browser).search("engineer", max_results=25)


def test_search_preserves_browser_failure_stage():
    browser = FakeEgoBrowser(error=RuntimeError("Standort: navigation failed"))
    with pytest.raises(RuntimeError, match="Standort: navigation failed"):
        LinkedInSearcher(browser=browser).search("engineer", max_results=30)

def test_search_caps_results_after_deduplication():
    job = {"company": "A", "title": "Engineer", "url": "https://www.linkedin.com/jobs/view/101/"}
    later_job = {"company": "B", "title": "Designer", "url": "https://www.linkedin.com/jobs/view/202/"}
    browser = FakeEgoBrowser([[job, job, later_job]])

    results = LinkedInSearcher(browser=browser).search("engineer", max_results=1)

    assert [result.url for result in results] == [
        "https://www.linkedin.com/jobs/view/101/",
    ]
    assert len(browser.calls) == 1


def test_canonical_job_url_extracts_id_from_legacy_slug_path():
    assert canonical_job_url(
        "https://www.linkedin.com/jobs/view/software-engineer-at-example-12345/?trackingId=x"
    ) == "https://www.linkedin.com/jobs/view/12345/"
