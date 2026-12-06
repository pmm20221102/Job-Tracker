import sys
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui.job_question import JobQuestionDialog


def bare_dialog():
    dialog = JobQuestionDialog.__new__(JobQuestionDialog)
    dialog._queue = Queue()
    dialog._generation = 3
    dialog._closed = False
    dialog._running = False
    dialog._poll_after_id = None
    dialog._set_status = Mock()
    dialog._set_busy = Mock()
    dialog._render_result = Mock()
    dialog._schedule_poll = Mock()
    dialog._provider = Mock(return_value=["snapshot"])
    dialog._db_path = "jobs.sqlite"
    dialog._question = SimpleNamespace(get=lambda *_: "Python und Berlin")
    dialog._model = SimpleNamespace(get=lambda: "gemma4:e4b")
    dialog._qa_factory = Mock()
    return dialog


def test_submit_takes_snapshot_on_caller_and_starts_one_worker(monkeypatch):
    dialog = bare_dialog()
    calls = []

    class Thread:
        def __init__(self, *, target, args, daemon):
            calls.append((target, args, daemon))

        def start(self):
            calls[0][0](*calls[0][1])

    monkeypatch.setattr("ui.job_question.threading.Thread", Thread)
    dialog.submit()
    assert dialog._provider.call_count == 1
    dialog._set_busy.assert_called_once_with(True)
    assert len(calls) == 1
    assert calls[0][2] is True


def test_duplicate_submit_is_ignored_while_request_is_running():
    dialog = bare_dialog()
    dialog._running = True
    dialog.submit()
    dialog._provider.assert_not_called()
    dialog._qa_factory.assert_not_called()


def test_close_invalidates_worker_progress_and_result():
    dialog = bare_dialog()
    dialog._destroy = Mock()
    dialog.close()
    assert dialog._closed is True
    assert dialog._generation == 4
    dialog._queue.put((3, "result", object()))
    dialog._drain_queue()
    dialog._render_result.assert_not_called()


def test_close_cancels_the_tk_poll_before_destroying_the_window():
    dialog = bare_dialog()
    dialog._poll_after_id = "after#7"
    dialog.window = Mock()
    dialog.close()
    assert dialog.window.mock_calls[0].args == ("after#7",)
    dialog.window.after_cancel.assert_called_once_with("after#7")
    dialog.window.destroy.assert_called_once()


def test_worker_queues_progress_and_result_without_touching_tk():
    dialog = bare_dialog()
    result = object()

    class QA:
        def __init__(self, path):
            assert path == "jobs.sqlite"

        def ask(self, question, documents, *, model, on_progress, on_plan, is_current):
            assert question == "Python und Berlin"
            assert documents == ["snapshot"]
            assert model == "gemma4:e4b"
            on_progress("retrieve")
            on_plan("plan")
            assert is_current()
            return result

    dialog._qa_factory = QA
    dialog._run_worker(3, "Python und Berlin", ["snapshot"], "gemma4:e4b")
    assert dialog._queue.get_nowait() == (3, "progress", "retrieve")
    assert dialog._queue.get_nowait() == (3, "plan", "plan")
    assert dialog._queue.get_nowait() == (3, "result", result)


def test_plan_queue_event_renders_preview_before_final_result():
    dialog = bare_dialog()
    dialog._render_plan_preview = Mock()
    dialog._queue.put((3, "plan", "parsed-plan"))
    dialog._drain_queue()
    dialog._render_plan_preview.assert_called_once_with("parsed-plan")
