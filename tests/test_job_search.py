import sqlite3
from unittest.mock import Mock

import requests

from job_search import JobDocument, JobSearch, SearchHit


def job(job_id, description="", *, title="Engineer", company="Example", location="Berlin", requirements=""):
    return JobDocument(job_id, title, company, location, description, requirements)


def test_technical_terms_keep_their_meaning_and_require_all_keywords():
    search = JobSearch(":memory:")
    documents = [
        job(1, "Experience with C++ and ROS 2 is required."),
        job(2, "Experience with C and ROS2 is required."),
        job(3, "Experience with C++ is required."),
    ]

    assert [hit.job_id for hit in search.keyword_search(documents, "C++ ROS2")] == [1]
    assert [hit.job_id for hit in search.keyword_search(documents, "C ROS 2")] == [2]
    assert "C++ and ROS 2" in search.keyword_search(documents, "C++ ROS2")[0].evidence


def test_version_suffix_does_not_make_cpp_look_like_c():
    search = JobSearch(":memory:")
    documents = [job(1, "Experience with C++17."), job(2, "Experience with C.")]
    assert [hit.job_id for hit in search.keyword_search(documents, "C++")] == [1]
    assert [hit.job_id for hit in search.keyword_search(documents, "C")] == [2]


def test_keyword_evidence_can_come_from_saved_requirements():
    search = JobSearch(":memory:")
    documents = [
        job(1, "A generic introduction.", requirements='{"skills": ["Python required"]}'),
    ]
    assert "Python required" in search.keyword_search(documents, "Python")[0].evidence


def test_keyword_search_supports_language_aliases_chinese_and_saved_metadata():
    search = JobSearch(":memory:")
    documents = [
        job(1, "Deutschkenntnisse hilfreich. Deutsch B2 erforderlich. 机器人感知算法。"),
        job(2, "German A2 required.", title="Developer", company="Open Robotics"),
    ]
    assert [hit.job_id for hit in search.keyword_search(documents, "德语 B2")] == [1]
    assert [hit.job_id for hit in search.keyword_search(documents, "机器人感知")] == [1]
    assert [hit.job_id for hit in search.keyword_search(documents, "Open Robo")] == [2]


def test_language_levels_are_tied_to_the_correct_language():
    search = JobSearch(":memory:")
    documents = [
        job(1, "Deutsch C1 und Englisch B2."),
        job(2, "Deutschkenntnisse: mindestens B2. Englisch A2."),
    ]
    assert [hit.job_id for hit in search.keyword_search(documents, "德语 B2")] == [2]


def test_cached_keyword_index_tracks_edits_and_deletions():
    search = JobSearch(":memory:")
    assert search.keyword_search([job(1, "Python")], "Python")
    assert search.keyword_search([job(1, "Rust")], "Python") == []
    assert search.keyword_search([job(1, "Rust"), job(2, "Rust")], "Rust")
    assert [hit.job_id for hit in search.keyword_search([job(2, "Rust")], "Rust")] == [2]


def test_evidence_keeps_required_and_preferred_wording():
    search = JobSearch(":memory:")
    documents = [
        job(1, "Docker is preferred.\nPython is required."),
    ]
    hit = search.keyword_search(documents, "Docker Python")[0]
    assert "Docker is preferred." in hit.evidence
    assert "Python is required." in hit.evidence


def test_evidence_keeps_late_keyword_inside_first_visible_excerpt():
    search = JobSearch(":memory:")
    document = job(1, ("Company overview " * 8) + "Python required for robotics.")
    hit = search.keyword_search([document], "Python")[0]
    assert "Python" in hit.evidence[:100]


def test_embedding_failure_preserves_keyword_results(monkeypatch):
    search = JobSearch(":memory:")
    documents = [job(1, "Python required.")]
    keyword = search.keyword_search(documents, "Python")
    monkeypatch.setattr(search, "_embed", Mock(side_effect=requests.ConnectionError))
    assert search.semantic_search(documents, "Python", keyword) is None
    assert [hit.job_id for hit in keyword] == [1]


def test_obsolete_query_stops_after_the_current_embedding_batch(monkeypatch):
    search = JobSearch(":memory:")
    documents = [job(job_id, "A robotics role.") for job_id in range(20)]
    current = True
    calls = []

    def embed(texts):
        nonlocal current
        calls.append(texts)
        if len(calls) > 1:
            current = False
        return [[1, 0] for _ in texts]

    monkeypatch.setattr(search, "_embed", embed)
    assert search.semantic_search(documents, "Roboter", [], is_current=lambda: current) is None
    assert [len(call) for call in calls] == [1, 16]


def test_semantic_results_follow_exact_hits_and_keep_explicit_skill_constraint(monkeypatch):
    search = JobSearch(":memory:")
    documents = [
        job(1, "Python experience in autonomous navigation."),
        job(2, "Python für die Pfadplanung von Robotern."),
        job(3, "Pfadplanung von Robotern mit Java."),
    ]
    keyword = [SearchHit(1, "Python experience in autonomous navigation.", "keyword")]
    monkeypatch.setattr(search, "_embed", Mock(side_effect=[[[1, 0]], [[1, 0], [1, 0], [1, 0]]]))
    hits = search.semantic_search(documents, "Python autonomous navigation", keyword)
    assert [(hit.job_id, hit.kind) for hit in hits] == [(1, "keyword"), (2, "semantic")]
    assert "Pfadplanung" in hits[1].evidence


def test_semantic_vectors_are_reused_after_restart_and_invalidated_on_edit(tmp_path, monkeypatch):
    path = str(tmp_path / "jobs.db")
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE jobs(id INTEGER PRIMARY KEY);
            INSERT INTO jobs VALUES (1);
            CREATE TABLE job_search_embeddings(
                job_id INTEGER PRIMARY KEY, model TEXT, fingerprint TEXT, vector TEXT,
                FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
            );
        """)

    search = JobSearch(path)
    first = Mock(side_effect=[[[1, 0]], [[1, 0]]])
    monkeypatch.setattr(search, "_embed", first)
    search.semantic_search([job(1, "Autonome Roboter")], "robotics", [])
    assert first.call_count == 2

    reopened = JobSearch(path)
    following = Mock(return_value=[[1, 0]])
    monkeypatch.setattr(reopened, "_embed", following)
    reopened.semantic_search([job(1, "Autonome Roboter")], "robotics", [])
    assert following.call_count == 1
    reopened.semantic_search([job(1, "Embedded Linux")], "robotics", [])
    assert following.call_count == 3
