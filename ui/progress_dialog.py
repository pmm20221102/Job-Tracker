"""Progress dialog for batch operations."""

import logging
import threading
import time

import customtkinter as ctk
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_PRIMARY, CLR_PRIMARY_HOVER,
    CLR_SUCCESS, CLR_DANGER, CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_HEADING, FONT_BODY, FONT_SMALL,
    PAD_MD, PAD_LG, RADIUS_MD, RADIUS_LG,
)


logger = logging.getLogger(__name__)


class ProgressDialog(ctk.CTkToplevel):
    """Modal dialog showing progress for batch operations."""

    def __init__(self, master, title: str, total: int, operation_type: str = "fetch"):
        super().__init__(master)
        self.title(title)
        self.geometry("500x300")
        self.resizable(False, False)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        self.total = total
        self.current = 0
        self.operation_type = operation_type
        self._cancelled = False

        # Main frame
        main = ctk.CTkFrame(self, fg_color=CLR_BG)
        main.pack(fill="both", expand=True, padx=PAD_LG, pady=PAD_LG)

        # Title
        ctk.CTkLabel(
            main, text=title,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(pady=(0, PAD_MD))

        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(main, height=20, corner_radius=RADIUS_MD)
        self.progress_bar.pack(fill="x", pady=(0, PAD_MD))
        self.progress_bar.set(0)

        # Status label
        self.status_label = ctk.CTkLabel(
            main, text="Vorbereitung...",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_SEC,
        )
        self.status_label.pack(pady=(0, PAD_MD))

        # Stats frame
        stats_frame = ctk.CTkFrame(main, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        stats_frame.pack(fill="x", pady=(0, PAD_MD))

        self.stats_label = ctk.CTkLabel(
            stats_frame, text="0 / 0",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
            text_color=CLR_TEXT,
        )
        self.stats_label.pack(pady=PAD_MD)

        # Detail label
        self.detail_label = ctk.CTkLabel(
            main, text="",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
            text_color=CLR_TEXT_MUTED, wraplength=450,
        )
        self.detail_label.pack(pady=(0, PAD_MD))

        # Cancel button
        self.cancel_btn = ctk.CTkButton(
            main, text="Abbrechen", width=100, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_DANGER,
            command=self._cancel,
        )
        self.cancel_btn.pack()

        # Result callback
        self._on_complete = None

    def update_progress(self, current: int, total: int, status: str = "", detail: str = ""):
        """Update progress bar and status."""
        self.current = current
        self.total = total

        if total > 0:
            self.progress_bar.set(current / total)

        self.stats_label.configure(text=f"{current} / {total}")
        if status:
            self.status_label.configure(text=status)
        if detail:
            self.detail_label.configure(text=detail)

        self.update_idletasks()

    def finish(self, success: int, fail: int, error: str | None = None):
        completed = success + fail
        status = "Abgebrochen" if self.is_cancelled else "Abgeschlossen"
        detail = f"Erfolgreich: {success} | Fehlgeschlagen: {fail}"
        if error:
            detail += f"\n{error}"
        self.update_progress(completed, self.total, status, detail)
        self.cancel_btn.configure(text="Schliessen", command=self.destroy, state="normal")
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _cancel(self):
        self._cancelled = True
        self.cancel_btn.configure(state="disabled")
        self.status_label.configure(text="Abbruch nach der aktuellen Stelle...")

    @property
    def is_cancelled(self):
        return self._cancelled


def _run_batch(master, jobs, title, process, on_complete, delay=0):
    """Run one operation per job and keep the modal dialog until the worker stops."""
    total = len(jobs)
    dialog = ProgressDialog(master, title, total)

    def worker():
        success = 0
        fail = 0
        first_error = None
        for index, job in enumerate(jobs):
            if dialog.is_cancelled:
                break
            master.after(0, lambda i=index, current_job=job: dialog.update_progress(
                i, total, f"{current_job.company} - {current_job.title}",
            ))
            try:
                if process(job):
                    success += 1
                else:
                    fail += 1
            except Exception as exc:
                logger.exception("Batch processing failed for job %s", job.id)
                first_error = first_error or str(exc)
                fail += 1
            master.after(0, lambda s=success, f=fail: dialog.update_progress(
                s + f, total, detail=f"Erfolg: {s} | Fehlgeschlagen: {f}",
            ))
            if delay and index + 1 < total and not dialog.is_cancelled:
                time.sleep(delay)

        def finish():
            dialog.finish(success, fail, first_error)
            if on_complete:
                on_complete(success, fail)

        master.after(0, finish)

    threading.Thread(target=worker, daemon=True).start()
    return dialog


def run_batch_fetch(master, db, jobs, on_complete=None):
    """Fetch descriptions for the selected jobs."""
    from automation import fetch_job_description

    def process(job):
        jd = fetch_job_description(job, db, timeout=90)
        if jd is not None and jd.fetch_error:
            raise RuntimeError(jd.fetch_error)
        return jd is not None and jd.fetch_status == "success"

    return _run_batch(master, jobs, "Beschreibung abrufen", process, on_complete, delay=1)


def run_batch_analyze(master, db, jobs, resume, model="mistral", on_complete=None):
    """Run match analysis for the selected jobs."""
    from automation import analyze_job

    def process(job):
        return analyze_job(job, db, resume, model=model) is not None

    return _run_batch(master, jobs, "Passungsanalyse", process, on_complete, delay=5)


def run_batch_import(master, db, jobs, resume, on_complete=None):
    """Fetch newly imported positions and analyze them when a default resume exists."""
    from automation import analyze_job, fetch_job_description

    def process(job):
        if job.url:
            jd = fetch_job_description(job, db, timeout=90)
            if jd is not None and jd.fetch_error:
                raise RuntimeError(jd.fetch_error)
            if jd is None or jd.fetch_status != "success":
                return False
        else:
            jd = db.get_job_description_by_job_id(job.id)
            if jd is None or not jd.content.strip():
                return False

        return resume is None or analyze_job(job, db, resume) is not None

    return _run_batch(master, jobs, "Importierte Stellen verarbeiten", process, on_complete, delay=1)


class ModelSelectDialog(ctk.CTkToplevel):
    """Dialog to select Ollama model for analysis."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Modell auswaehlen")
        self.geometry("400x200")
        self.resizable(False, False)
        self.grab_set()

        self.selected_model = None

        main = ctk.CTkFrame(self, fg_color=CLR_BG)
        main.pack(fill="both", expand=True, padx=PAD_LG, pady=PAD_LG)

        ctk.CTkLabel(
            main, text="Ollama-Modell auswaehlen",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(pady=(0, PAD_MD))

        # Scan available models
        models = self._scan_models()

        self.model_var = ctk.StringVar(value=models[0] if models else "mistral")
        ctk.CTkOptionMenu(
            main, variable=self.model_var,
            values=models, width=300, height=36,
            corner_radius=RADIUS_MD,
        ).pack(pady=(0, PAD_MD))

        # Buttons
        btn_frame = ctk.CTkFrame(main, fg_color="transparent")
        btn_frame.pack()

        ctk.CTkButton(
            btn_frame, text="Abbrechen", width=100, height=36,
            corner_radius=RADIUS_MD, fg_color="#555555",
            command=self.destroy,
        ).pack(side="left", padx=PAD_MD)

        ctk.CTkButton(
            btn_frame, text="Starten", width=100, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER,
            command=self._confirm,
        ).pack(side="left", padx=PAD_MD)

    def _scan_models(self):
        """Scan locally installed Ollama models."""
        try:
            import requests
            resp = requests.get("http://localhost:11434/api/tags", timeout=3)
            resp.raise_for_status()
            models = resp.json().get("models", [])
            return [m["name"] for m in models] if models else ["mistral"]
        except Exception:
            return ["mistral"]

    def _confirm(self):
        self.selected_model = self.model_var.get()
        self.destroy()
