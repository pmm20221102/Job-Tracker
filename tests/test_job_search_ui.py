import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui.job_list import JobListView
from job_search import SearchHit


def bare_view():
    view = JobListView.__new__(JobListView)
    view.jobs = [SimpleNamespace(id=1), SimpleNamespace(id=2), SimpleNamespace(id=3)]
    view._search_generation = 7
    view._search_query = "Python"
    view._search_hits = []
    view.displayed_jobs = view.jobs
    view.search_var = SimpleNamespace(get=lambda: "Python")
    view.search_status_var = SimpleNamespace(set=Mock())
    view._filter = Mock()
    return view


def test_search_hits_limit_jobs_and_keep_hit_order():
    view = bare_view()
    view._search_hits = [SearchHit(job_id=3, evidence="Python skill", kind="keyword"),
                         SearchHit(job_id=1, evidence="Python required", kind="semantic")]
    assert view._jobs_from_hits() == [view.jobs[2], view.jobs[0]]


def test_stale_search_result_is_ignored_and_does_not_replace_status():
    view = bare_view()
    view._search_hits = [SearchHit(job_id=3, evidence="new", kind="keyword")]
    view._accept_search_results(6, [SearchHit(job_id=1, evidence="old", kind="semantic")])
    assert view._search_hits[0].job_id == 3
    view.search_status_var.set.assert_not_called()
    view._filter.assert_not_called()


def test_evidence_excerpt_is_compact_and_keeps_source_text():
    evidence = "Built Python services; wrote tests. " * 8
    shown = JobListView._evidence_excerpt(evidence)
    assert shown.startswith("Built Python services; wrote tests.")
    assert len(shown) <= 120
    assert shown.endswith("…")

def test_status_and_score_filters_apply_to_search_hit_jobs():
    jobs = [
        SimpleNamespace(id=1, status="Bewerben", match_score=80),
        SimpleNamespace(id=2, status="Bewerben", match_score=62),
        SimpleNamespace(id=3, status="Abgelehnt", match_score=88),
    ]
    filtered = JobListView._apply_status_score_filters(jobs, "Bewerben", "50-69")
    assert [job.id for job in filtered] == [2]

def test_evidence_summary_marks_combined_keyword_and_semantic_results():
    view = bare_view()
    view._search_hits = [
        SearchHit(job_id=2, evidence="Python skill", kind="keyword"),
        SearchHit(job_id=1, evidence="Built APIs", kind="semantic"),
    ]
    view._update_search_status()
    view._update_search_status()
    assert view.search_status_var.set.call_args.args[0] == "Kombinierte Suche · 2 Treffer"
    view.displayed_jobs = [view.jobs[1]]
    view._update_search_status()
    shown = view.search_status_var.set.call_args.args[0]
    assert shown == "Schlagwortsuche · 1 Treffer"

def test_refresh_invalidates_cached_query_and_re_filters_latest_database_snapshot():
    view = bare_view()
    view.rows_frame = SimpleNamespace(winfo_children=lambda: [])
    view.db = SimpleNamespace(get_all_jobs=Mock(return_value=[SimpleNamespace(id=4)]))
    view._filter = Mock()
    view._semantic_pending = (7, [], "Python", [])
    view._refresh()
    assert view.jobs[0].id == 4
    assert view._search_query == ""
    assert view._search_generation == 8
    assert view._semantic_pending is None
    view._filter.assert_called_once()


def test_accept_rejects_results_when_entry_changed_during_debounce():
    view = bare_view()
    view.search_var = SimpleNamespace(get=lambda: "Rust")
    view._search_hits = [SearchHit(job_id=3, evidence="current", kind="keyword")]
    view._accept_search_results(7, [SearchHit(job_id=1, evidence="stale", kind="semantic")])
    assert view._search_hits[0].job_id == 3
    view.search_status_var.set.assert_not_called()
    view._filter.assert_not_called()


def test_semantic_queue_runs_one_job_and_only_keeps_latest_pending(monkeypatch):
    view = bare_view()
    view._semantic_running = True
    view._semantic_pending = None
    view._start_semantic_search = Mock()
    view._schedule_semantic_search((8, [], "Rust", []))
    view._schedule_semantic_search((9, [], "Go", []))
    assert view._semantic_pending[0:3] == (9, [], "Go")
    view._start_semantic_search.assert_not_called()


def test_semantic_completion_starts_only_the_latest_pending_search():
    view = bare_view()
    view._search_queue = __import__("queue").Queue()
    view._search_queue.put(("done", 7, None))
    view._semantic_running = True
    latest = (7, [], "Python", [])
    view._semantic_pending = latest
    view._start_semantic_search = Mock()
    view.winfo_exists = Mock(return_value=False)
    view._drain_search_queue()
    assert view._semantic_running is False
    assert view._semantic_pending is None
    view._start_semantic_search.assert_called_once_with(latest)

def test_search_change_invalidates_inflight_generation_immediately():
    view = bare_view()
    view._semantic_pending = (7, [], "Python", [])
    view._debounce_after_id = None
    view.after = Mock(return_value="timer")
    view._on_search_change()
    assert view._search_generation == 8
    assert view._search_query == ""
    assert view._semantic_pending is None
    view.after.assert_called_once()


def test_semantic_worker_receives_thread_safe_current_generation_callback():
    view = bare_view()
    view._search_queue = __import__("queue").Queue()
    view.job_search = SimpleNamespace(semantic_search=Mock(return_value=None))
    view._run_semantic_search(7, [], "Python", [])
    current = view.job_search.semantic_search.call_args.kwargs["is_current"]
    assert current() is True
    view._search_generation += 1
    assert current() is False
