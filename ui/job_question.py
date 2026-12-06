"""Independent, thread-safe dialog for asking questions about saved jobs."""
import queue
import threading
import customtkinter as ctk

from ui.theme import (
    CLR_BG, CLR_CARD, CLR_CARD_ALT, CLR_PRIMARY, CLR_SUCCESS, CLR_DANGER,
    CLR_TEXT, CLR_TEXT_MUTED, FONT_BODY, FONT_HEADING, FONT_SMALL,
    PAD_SM, PAD_MD, PAD_LG, RADIUS_MD,
)


class JobQuestionDialog:
    """Tk front end for ``job_qa.JobQA``; worker threads only use a queue."""

    def __init__(self, master, db_path, documents_provider, on_open_job):
        self._db_path = db_path
        self._provider = documents_provider
        self._on_open_job = on_open_job
        self._queue = queue.Queue()
        self._generation = 0
        self._closed = False
        self._running = False
        self._poll_after_id = None
        self._qa_factory = None

        self.window = ctk.CTkToplevel(master)
        self.window.title("Stellen fragen")
        self.window.geometry("760x720")
        self.window.minsize(580, 480)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        ctk.CTkLabel(self.window, text="Fragen zu gespeicherten Stellen",
                     font=ctk.CTkFont(size=FONT_HEADING, weight="bold")).pack(
                         anchor="w", padx=PAD_LG, pady=(PAD_LG, PAD_SM))
        controls = ctk.CTkFrame(self.window, fg_color="transparent")
        controls.pack(fill="x", padx=PAD_LG, pady=PAD_SM)
        ctk.CTkLabel(controls, text="Modell", font=ctk.CTkFont(size=FONT_SMALL)).pack(side="left")
        self._model = ctk.CTkOptionMenu(controls, values=["mistral", "gemma4:e4b"], width=150)
        self._model.set("mistral")
        self._model.pack(side="left", padx=PAD_SM)
        self._status_var = ctk.StringVar(value="Bereit")
        ctk.CTkLabel(controls, textvariable=self._status_var,
                     text_color=CLR_TEXT_MUTED).pack(side="right")

        self._question = ctk.CTkTextbox(self.window, height=82, wrap="word")
        self._question.pack(fill="x", padx=PAD_LG, pady=PAD_SM)
        actions = ctk.CTkFrame(self.window, fg_color="transparent")
        actions.pack(fill="x", padx=PAD_LG, pady=(0, PAD_SM))
        self._submit_button = ctk.CTkButton(actions, text="Frage stellen", command=self.submit,
                                            fg_color=CLR_PRIMARY, width=130)
        self._submit_button.pack(side="left")

        self._results = ctk.CTkScrollableFrame(self.window, fg_color=CLR_CARD, corner_radius=RADIUS_MD)
        self._results.pack(fill="both", expand=True, padx=PAD_LG, pady=(PAD_SM, PAD_LG))
        self._schedule_poll()

    def _set_status(self, value):
        self._status_var.set(value)

    def _set_busy(self, busy):
        self._running = busy
        self._submit_button.configure(state="disabled" if busy else "normal")

    def submit(self):
        if self._closed or self._running:
            return
        question = self._question.get("1.0", "end-1c").strip()
        if not question:
            self._set_status("Bitte eine Frage eingeben")
            return
        try:
            # Database snapshot belongs to the Tk thread; the worker receives plain data.
            documents = self._provider()
        except Exception as exc:
            self._set_status(f"Daten konnten nicht geladen werden: {exc}")
            return
        self._generation += 1
        generation = self._generation
        model = self._model.get().strip() or "mistral"
        self._set_busy(True)
        self._set_status("parse · Frage wird vorbereitet")
        threading.Thread(target=self._run_worker,
                         args=(generation, question, documents, model), daemon=True).start()

    def _run_worker(self, generation, question, documents, model):
        try:
            if self._qa_factory is None:
                from job_qa import JobQA
                factory = JobQA
            else:
                factory = self._qa_factory
            qa = factory(self._db_path)

            def progress(stage):
                self._queue.put((generation, "progress", stage))

            def plan_ready(plan):
                self._queue.put((generation, "plan", plan))

            def is_current():
                return not self._closed and generation == self._generation

            result = qa.ask(question, documents, model=model,
                            on_progress=progress, on_plan=plan_ready,
                            is_current=is_current)
            self._queue.put((generation, "result", result))
        except Exception as exc:
            self._queue.put((generation, "error", str(exc)))

    def _schedule_poll(self):
        if not self._closed:
            self._poll_after_id = self.window.after(80, self._drain_queue)

    def _drain_queue(self):
        self._poll_after_id = None
        if self._closed:
            return
        while True:
            try:
                generation, kind, value = self._queue.get_nowait()
            except queue.Empty:
                break
            if generation != self._generation:
                continue
            if kind == "progress":
                labels = {"parse": "Frage wird ausgewertet", "retrieve": "Stellen werden gesucht",
                          "answer": "Antwort wird erstellt"}
                self._set_status(labels.get(value, str(value)))
            elif kind == "plan":
                self._render_plan_preview(value)
            elif kind == "result":
                self._render_result(value)
                self._set_busy(False)
                self._set_status("Fertig")
            else:
                self._set_busy(False)
                self._set_status(f"Fehler: {value}")
        self._schedule_poll()

    def _render_criteria(self, plan):
        for label, items in (("Erforderlich", plan.required), ("Bevorzugt", plan.preferred),
                             ("Ausgeschlossen", plan.excluded)):
            values = [item.text for item in (items or [])]
            ctk.CTkLabel(self._results, text=f"{label}: " + (", ".join(values) or "–"),
                         anchor="w", justify="left", wraplength=680,
                         text_color=CLR_TEXT_MUTED).pack(fill="x", padx=PAD_MD, pady=PAD_SM)

    def _clear_results(self):
        for child in self._results.winfo_children():
            child.destroy()

    def _render_plan_preview(self, plan):
        self._clear_results()
        ctk.CTkLabel(self._results, text="Suchbedingungen · Suche läuft weiter …",
                     font=ctk.CTkFont(size=FONT_BODY, weight="bold"), anchor="w").pack(
                         fill="x", padx=PAD_MD, pady=(PAD_MD, PAD_SM))
        self._render_criteria(plan)

    def _render_result(self, result):
        self._clear_results()
        plan = result.criteria
        self._render_criteria(plan)
        if result.answer and result.answer.strip():
            ctk.CTkLabel(self._results, text="Antwort", font=ctk.CTkFont(size=FONT_BODY, weight="bold"),
                         anchor="w").pack(fill="x", padx=PAD_MD, pady=(PAD_MD, PAD_SM))
            ctk.CTkLabel(self._results, text=result.answer, anchor="w", justify="left",
                         wraplength=680).pack(fill="x", padx=PAD_MD, pady=PAD_SM)
        recommendations = result.recommendations or []
        if not recommendations:
            ctk.CTkLabel(self._results, text="Keine passenden gespeicherten Stellen gefunden.",
                         text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=PAD_MD, pady=PAD_MD)
        for item in recommendations:
            card = ctk.CTkFrame(self._results, fg_color=CLR_CARD_ALT, corner_radius=RADIUS_MD)
            card.pack(fill="x", padx=PAD_MD, pady=PAD_SM)
            title = f"[{item.job_id}] " + " · ".join(
                part for part in (item.title, item.company, item.location) if part
            )
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=FONT_BODY, weight="bold"),
                         anchor="w", wraplength=600).pack(fill="x", padx=PAD_MD, pady=(PAD_MD, PAD_SM))
            ctk.CTkLabel(card, text=item.explanation or "", anchor="w", justify="left",
                         wraplength=650).pack(fill="x", padx=PAD_MD, pady=PAD_SM)
            unknown = getattr(item, "unknown_exclusions", ()) or ()
            if unknown:
                ctk.CTkLabel(card, text="Nicht sicher ausschließbar: " + ", ".join(unknown),
                             anchor="w", justify="left", wraplength=650,
                             text_color=CLR_TEXT_MUTED).pack(fill="x", padx=PAD_MD, pady=PAD_SM)
            for quote in item.quotes or []:
                text = getattr(quote, "text", str(quote))
                source = getattr(quote, "source", "")
                ctk.CTkLabel(card, text=f"„{text}“" + (f" — {source}" if source else ""),
                             anchor="w", justify="left", wraplength=650,
                             text_color=CLR_TEXT_MUTED).pack(fill="x", padx=PAD_MD, pady=PAD_SM)
            ctk.CTkButton(card, text="Stelle öffnen", width=120,
                          command=lambda job_id=item.job_id: self._on_open_job(job_id)).pack(
                              anchor="w", padx=PAD_MD, pady=(PAD_SM, PAD_MD))

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._generation += 1
        if self._poll_after_id is not None:
            self.window.after_cancel(self._poll_after_id)
            self._poll_after_id = None
        self._destroy()

    def _destroy(self):
        self.window.destroy()
