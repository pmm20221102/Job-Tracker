"""Job list view with table, search, and CRUD."""
import logging
import queue
import threading
import customtkinter as ctk
from tkinter import Menu, filedialog, messagebox
from CTkMessagebox import CTkMessagebox
from models import Job

logger = logging.getLogger(__name__)
from .job_form import JobForm
from exporter import export_to_excel
from ui.theme import (
    CLR_CARD, CLR_CARD_ALT, CLR_SURFACE, CLR_BORDER, CLR_PRIMARY_DIM,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_SUCCESS, CLR_SUCCESS_HOVER,
    CLR_DANGER, CLR_WARNING,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    STATUS_COLORS,
    FONT_TITLE, FONT_HEADING, FONT_BODY, FONT_SMALL, FONT_CAPTION,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG,
    RADIUS_MD, RADIUS_LG,
)


class JobListView(ctk.CTkFrame):
    """Main job list with embedded form toggle and job detail panel."""

    def __init__(self, master, db_module, on_select_job):
        super().__init__(master, fg_color="transparent")
        self.db = db_module
        self.on_select_job = on_select_job
        self.jobs = []
        self.selected_job = None
        self.displayed_jobs = []
        self._debounce_after_id = None
        self._search_generation = 0
        self._search_query = ""
        self._search_hits = []
        self._search_queue = queue.Queue()
        self._semantic_running = False
        self._semantic_pending = None
        try:
            from job_search import JobSearch
            self.job_search = JobSearch(db_module.db_path)
        except Exception as exc:
            logger.info("Job search unavailable; using legacy search: %s", exc)
            self.job_search = None

        # ---- List container (visible by default) ----
        self.list_container = ctk.CTkFrame(self, fg_color="transparent")
        self.list_container.pack(fill="both", expand=True)

        header = ctk.CTkFrame(self.list_container, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(20, PAD_MD))
        ctk.CTkLabel(
            header, text="Stellenangebote",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        ).pack(side="left")

        self.more_btn = ctk.CTkButton(
            header, text="Mehr  ▾", width=82, height=34, fg_color=CLR_SURFACE,
            hover_color=CLR_BORDER, command=self._show_list_actions,
        )
        self.more_btn.pack(side="right")
        ctk.CTkButton(
            header, text="Neue Stelle", width=108, height=34, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, command=self._add_job,
        ).pack(side="right", padx=PAD_SM)
        ctk.CTkButton(
            header, text="Stellen fragen", width=114, height=34, fg_color=CLR_SURFACE,
            hover_color=CLR_BORDER, command=self._open_job_question,
        ).pack(side="right")

        filters = ctk.CTkFrame(self.list_container, fg_color="transparent")
        filters.pack(fill="x", padx=PAD_LG, pady=(0, PAD_SM))
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._on_search_change())
        ctk.CTkLabel(filters, text="Suche", text_color=CLR_TEXT_SEC).pack(
            side="left", padx=(0, PAD_SM),
        )
        ctk.CTkEntry(
            filters, textvariable=self.search_var, width=120, height=36,
            fg_color=CLR_CARD, border_color=CLR_BORDER, text_color=CLR_TEXT,
        ).pack(side="left", fill="x", expand=True)
        self.filter_var = ctk.StringVar(value="Status: Alle")
        self.score_filter_var = ctk.StringVar(value="Punkte: Alle")
        for variable, values, width in (
            (self.filter_var, ["Status: Alle"] + Job.STATUSES, 162),
            (self.score_filter_var, ["Punkte: Alle", "70+", "50-69", "30-49", "<30", "Kein Score"], 112),
        ):
            ctk.CTkOptionMenu(
                filters, variable=variable, values=values, width=width, height=36,
                fg_color=CLR_SURFACE, button_color=CLR_SURFACE, button_hover_color=CLR_BORDER,
                command=lambda _: self._filter(),
            ).pack(side="left", padx=(PAD_SM, 0))

        status_row = ctk.CTkFrame(self.list_container, fg_color="transparent")
        status_row.pack(fill="x", padx=PAD_LG, pady=(0, PAD_XS))
        self.search_status_var = ctk.StringVar(value="")
        ctk.CTkLabel(
            status_row, textvariable=self.search_status_var, height=22,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_TEXT_MUTED, anchor="w",
        ).pack(side="left", fill="x", expand=True)
        self.selected_count_label = ctk.CTkLabel(
            status_row, text="", height=22,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_TEXT_SEC,
        )
        self.selected_count_label.pack(side="right")
        self._selected_ids = set()

        table = ctk.CTkFrame(self.list_container, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        table.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))
        headings = ctk.CTkFrame(table, fg_color="transparent")
        headings.pack(fill="x", padx=(0, 18))
        self._configure_columns(headings)
        self._select_all_var = ctk.BooleanVar(value=False)
        self._select_all_chk = ctk.CTkCheckBox(
            headings, text="", variable=self._select_all_var, width=21,
            checkbox_width=17, checkbox_height=17, border_color=CLR_BORDER,
            command=self._toggle_select_all, fg_color=CLR_PRIMARY,
        )
        self._select_all_chk.grid(row=0, column=0, padx=(PAD_MD, 0))
        for column, title in enumerate(("Stelle", "Status", "Punkte"), start=1):
            ctk.CTkLabel(
                headings, text=title, anchor="w",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL, weight="bold"),
                text_color=CLR_TEXT_MUTED,
            ).grid(row=0, column=column, sticky="ew", padx=PAD_SM, pady=PAD_SM)
        self.rows_frame = ctk.CTkScrollableFrame(table, fg_color="transparent")
        self.rows_frame.pack(fill="both", expand=True, pady=(0, PAD_XS))

        # ---- Detail container (hidden initially) ----
        self.detail_container = ctk.CTkFrame(self, fg_color="transparent")

        # ---- Form container (hidden initially) ----
        self.form = JobForm(
            self, db_module,
            on_save=self._on_form_save,
            on_cancel=self._show_list,
        )
        self.form.pack_forget()

        self._refresh()
        self.after(40, self._drain_search_queue)

    @staticmethod
    def _configure_columns(frame):
        frame.grid_columnconfigure(0, minsize=42)
        frame.grid_columnconfigure(1, weight=1)
        frame.grid_columnconfigure(2, minsize=172)
        frame.grid_columnconfigure(3, minsize=78)

    def _show_actions(self, anchor, actions):
        menu = Menu(
            anchor, tearoff=False, background=CLR_CARD, foreground=CLR_TEXT,
            activebackground=CLR_PRIMARY_DIM, activeforeground=CLR_TEXT,
            disabledforeground=CLR_TEXT_MUTED, font=("Segoe UI", 10),
        )
        for label, command, enabled in actions:
            menu.add_command(label=label, command=command, state="normal" if enabled else "disabled")
        try:
            menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())
        finally:
            menu.grab_release()
        return menu

    def _show_list_actions(self):
        selected = bool(self._selected_ids)
        if hasattr(self, "_list_menu"):
            self._list_menu.destroy()
        self._list_menu = self._show_actions(self.more_btn, [
            ("Excel exportieren", self._export_excel, bool(self.displayed_jobs)),
            ("Beschreibungen abrufen", self._batch_fetch_descriptions, selected),
            ("Passungsanalyse starten", self._batch_analyze, selected),
            ("Auswahl löschen", self._batch_delete, selected),
        ])

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    def _refresh(self):
        self._search_generation += 1
        self._search_query = ""
        self._search_hits = []
        self._semantic_pending = None
        self._update_search_status()
        for w in self.rows_frame.winfo_children():
            w.destroy()
        self.jobs = self.db.get_all_jobs()
        self._filter()

    def _debounced_filter(self):
        if self._debounce_after_id is not None:
            self.after_cancel(self._debounce_after_id)
        self._debounce_after_id = self.after(250, self._filter)

    def _on_search_change(self):
        # Invalidate in-flight semantic work immediately, before the debounce fires.
        self._search_generation += 1
        self._search_query = ""
        self._semantic_pending = None
        self._debounced_filter()

    def _jobs_from_hits(self):
        by_id = {job.id: job for job in self.jobs}
        return [by_id[hit.job_id] for hit in self._search_hits if hit.job_id in by_id]

    @staticmethod
    def _evidence_excerpt(evidence, limit=120):
        excerpt = " ".join((evidence or "").split())
        if len(excerpt) > limit:
            excerpt = excerpt[:limit - 3].rstrip() + "…"
        return excerpt

    def _update_search_status(self):
        if not self._search_query:
            self.search_status_var.set("")
            return
        visible_ids = {job.id for job in self.displayed_jobs}
        visible_hits = [hit for hit in self._search_hits if hit.job_id in visible_ids]
        kinds = {hit.kind for hit in visible_hits}
        if kinds == {"keyword", "semantic"}:
            mode = "Kombinierte Suche"
        elif kinds == {"semantic"}:
            mode = "Semantische Suche"
        else:
            mode = "Schlagwortsuche"
        count = len({hit.job_id for hit in visible_hits})
        self.search_status_var.set(f"{mode} · {count} Treffer")

    def _accept_search_results(self, generation, hits):
        if (generation != self._search_generation
                or self.search_var.get().strip() != self._search_query):
            return
        self._search_hits = hits or []
        self._filter()

    def _drain_search_queue(self):
        try:
            while True:
                result_type, generation, hits = self._search_queue.get_nowait()
                if result_type == "result":
                    self._accept_search_results(generation, hits)
                elif result_type == "done":
                    self._semantic_running = False
                    pending = self._semantic_pending
                    self._semantic_pending = None
                    if pending and pending[0] == self._search_generation:
                        self._start_semantic_search(pending)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(40, self._drain_search_queue)

    def _run_semantic_search(self, generation, docs, query, keyword_hits):
        try:
            hits = self.job_search.semantic_search(
                docs, query, keyword_hits,
                is_current=lambda: generation == self._search_generation,
            )
            if hits is not None:
                self._search_queue.put(("result", generation, hits))
        except Exception as exc:
            logger.info("Semantic job search unavailable: %s", exc)
        finally:
            self._search_queue.put(("done", generation, None))

    def _schedule_semantic_search(self, task):
        if self._semantic_running:
            self._semantic_pending = task
        else:
            self._start_semantic_search(task)

    def _start_semantic_search(self, task):
        generation, documents, query, keyword_hits = task
        if (generation != self._search_generation
                or query != self.search_var.get().strip()):
            return
        self._semantic_running = True
        worker = threading.Thread(
            target=self._run_semantic_search,
            args=(generation, documents, query, keyword_hits),
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError as exc:
            self._semantic_running = False
            logger.info("Could not start semantic job search: %s", exc)

    @staticmethod
    def _apply_status_score_filters(jobs, status_filter, score_filter):
        if status_filter != "Alle":
            jobs = [job for job in jobs if job.status == status_filter]
        if score_filter == "70+":
            jobs = [job for job in jobs if job.match_score is not None and job.match_score >= 70]
        elif score_filter == "50-69":
            jobs = [job for job in jobs if job.match_score is not None and 50 <= job.match_score < 70]
        elif score_filter == "30-49":
            jobs = [job for job in jobs if job.match_score is not None and 30 <= job.match_score < 50]
        elif score_filter == "<30":
            jobs = [job for job in jobs if job.match_score is not None and job.match_score < 30]
        elif score_filter == "Kein Score":
            jobs = [job for job in jobs if job.match_score is None]
        return jobs

    def _filter(self):
        self._debounce_after_id = None
        for w in self.rows_frame.winfo_children():
            w.destroy()

        query = self.search_var.get().strip()
        status_filter = self.filter_var.get().removeprefix("Status: ")
        score_filter = self.score_filter_var.get().removeprefix("Punkte: ")

        if query and self.job_search is not None:
            if query != self._search_query:
                self._search_generation += 1
                self._search_query = query
                try:
                    documents = self.db.get_job_search_documents()
                    self._search_hits = self.job_search.keyword_search(documents, query)
                    self._update_search_status()
                    self._schedule_semantic_search((
                        self._search_generation, documents, query, list(self._search_hits),
                    ))
                except Exception as exc:
                    logger.info("Keyword job search unavailable; using legacy search: %s", exc)
                    self._search_hits = []
                    self._search_query = ""
                    self._update_search_status()
                    jobs = self.db.search_jobs(query)
                else:
                    jobs = self._jobs_from_hits()
            else:
                jobs = self._jobs_from_hits()
        else:
            if not query:
                self._search_generation += 1
                self._search_query = ""
                self._search_hits = []
                self._update_search_status()
            jobs = self.db.search_jobs(query) if query else self.jobs
        jobs = self._apply_status_score_filters(jobs, status_filter, score_filter)

        self.displayed_jobs = jobs
        self._update_search_status()
        evidence_by_id = {hit.job_id: hit.evidence for hit in self._search_hits}

        for i, job in enumerate(jobs):
            evidence = self._evidence_excerpt(evidence_by_id.get(job.id))
            row = ctk.CTkFrame(
                self.rows_frame, fg_color=CLR_CARD_ALT if i % 2 else CLR_CARD,
                corner_radius=0, height=76 if evidence else 60,
            )
            row.pack(fill="x", pady=(0, 1))
            row.grid_propagate(False)
            row.grid_rowconfigure(0, weight=1)
            self._configure_columns(row)

            checked = ctk.BooleanVar(value=job.id in self._selected_ids)
            ctk.CTkCheckBox(
                row, text="", variable=checked, width=21,
                checkbox_width=17, checkbox_height=17, border_color=CLR_BORDER,
                command=lambda j=job, v=checked: self._toggle_select(j, v.get()),
                fg_color=CLR_PRIMARY, hover_color=CLR_PRIMARY_HOVER,
            ).grid(row=0, column=0, padx=(PAD_MD, 0))

            position = ctk.CTkFrame(
                row, fg_color="transparent", width=120, height=66 if evidence else 49,
            )
            position.grid(row=0, column=1, sticky="ew", padx=PAD_SM)
            position.grid_propagate(False)
            position.grid_columnconfigure(0, weight=1)

            def label(parent, text, color, size=FONT_BODY, bold=False):
                return ctk.CTkLabel(
                    parent, text=text, anchor="w", justify="left", height=size + 5,
                    text_color=color,
                    font=ctk.CTkFont(family="Segoe UI", size=size, weight="bold" if bold else "normal"),
                )

            title = label(position, job.title or "—", CLR_TEXT, bold=True)
            title.grid(row=0, column=0, sticky="ew")
            position.bind("<Configure>", lambda event, widget=title: widget.configure(
                wraplength=self._reverse_widget_scaling(max(event.width - 6, 1)),
            ))
            metadata = " · ".join(part for part in (job.company, job.location) if part)
            subtitle = label(position, metadata, CLR_TEXT_MUTED, FONT_SMALL)
            subtitle.grid(row=1, column=0, sticky="ew")
            clickable = [row, position, title, subtitle]
            if evidence:
                excerpt = label(position, evidence, CLR_TEXT_SEC, FONT_CAPTION)
                excerpt.grid(row=2, column=0, sticky="ew")
                clickable.append(excerpt)

            status = label(row, job.status or "—", STATUS_COLORS.get(job.status, CLR_TEXT_MUTED), FONT_SMALL)
            status.grid(row=0, column=2, sticky="ew", padx=PAD_SM)
            score_text = str(job.match_score) if job.match_score is not None else "—"
            score_color = CLR_SUCCESS if job.match_score is not None and job.match_score >= 70 else CLR_TEXT_MUTED
            score = label(row, score_text, score_color, bold=True)
            score.grid(row=0, column=3, sticky="ew", padx=PAD_SM)
            clickable.extend((status, score))

            for widget in clickable:
                widget.bind("<Button-1>", lambda event, idx=i: self._select(idx))
                widget.bind("<Double-1>", lambda event, idx=i: self._open_edit(idx))

        if not jobs:
            ctk.CTkLabel(
                self.rows_frame,
                text=("Keine passenden Stellen gefunden."
                      if query or status_filter != "Alle" or score_filter != "Alle"
                      else "Noch keine Stellen gespeichert."),
                text_color=CLR_TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                justify="center",
            ).pack(pady=60)

        self._select_all_var.set(bool(jobs) and all(job.id in self._selected_ids for job in jobs))

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------
    def _select(self, idx):
        if idx < 0 or idx >= len(self.displayed_jobs):
            return
        self.selected_job = self.displayed_jobs[idx]
        self.on_select_job(self.selected_job)
        self._show_detail(self.selected_job)

    def _open_job_question(self):
        from ui.job_question import JobQuestionDialog

        dialog = getattr(self, "_job_question_dialog", None)
        if dialog is not None and dialog.window.winfo_exists():
            dialog.window.lift()
            dialog.window.focus()
            return
        self._job_question_dialog = JobQuestionDialog(
            self.winfo_toplevel(), self.db.db_path,
            self.db.get_job_search_documents, self._open_job_from_question,
        )

    def _open_job_from_question(self, job_id):
        job = next((candidate for candidate in self.jobs if candidate.id == job_id), None)
        if job is None:
            # Refresh the local list in case the referenced job was added after opening.
            job = next((candidate for candidate in self.db.get_all_jobs()
                        if candidate.id == job_id), None)
        if job is None:
            return
        self._job_question_dialog.close()
        self.selected_job = job
        self.on_select_job(job)
        self._show_detail(job)

    def _open_edit(self, idx):
        self._select(idx)
        self._show_form(job_id=self.selected_job.id)

    # ------------------------------------------------------------------
    # Batch selection
    # ------------------------------------------------------------------
    def _toggle_select(self, job, checked):
        """Toggle job selection for batch operations."""
        if checked:
            self._selected_ids.add(job.id)
        else:
            self._selected_ids.discard(job.id)
        self._select_all_var.set(bool(self.displayed_jobs) and all(
            visible.id in self._selected_ids for visible in self.displayed_jobs
        ))
        self._update_batch_ui()

    def _toggle_select_all(self):
        """Select or deselect all visible jobs."""
        if self._select_all_var.get():
            # Select all
            for job in self.displayed_jobs:
                self._selected_ids.add(job.id)
        else:
            # Deselect all
            self._selected_ids.clear()
        self._update_batch_ui()
        self._filter()  # Refresh to update checkboxes

    def _update_batch_ui(self):
        """Update batch operation UI based on selection."""
        count = len(self._selected_ids)
        self.selected_count_label.configure(text=f"{count} ausgewählt" if count else "")

    def _batch_delete(self):
        """Delete all selected jobs."""
        if not self._selected_ids:
            return

        count = len(self._selected_ids)
        answer = messagebox.askyesno(
            "Loeschen bestaetigen",
            f"Moechten Sie {count} Stelle(n) wirklich loeschen?",
        )
        if not answer:
            return

        for job_id in list(self._selected_ids):
            self.db.delete_job(job_id)

        self._selected_ids.clear()
        self._update_batch_ui()
        self._refresh()

    def _batch_fetch_descriptions(self):
        """Fetch job descriptions for all selected jobs with progress dialog."""
        if not self._selected_ids:
            return

        jobs_to_fetch = [self.db.get_job(jid) for jid in list(self._selected_ids)]
        jobs_to_fetch = [j for j in jobs_to_fetch if j and j.url]

        if not jobs_to_fetch:
            messagebox.showinfo("Hinweis", "Keine Stellen mit URL ausgewaehlt.")
            return

        from ui.progress_dialog import run_batch_fetch

        def on_complete(success, fail):
            self._refresh()

        run_batch_fetch(self.winfo_toplevel(), self.db, jobs_to_fetch, on_complete=on_complete)

    def _batch_analyze(self):
        """Run match analysis for all selected jobs with model selection."""
        if not self._selected_ids:
            return

        default_resume = self.db.get_default_resume()
        if not default_resume:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Lebenslauf als Standard hochladen.")
            return

        # Show model selection dialog first
        from ui.progress_dialog import ModelSelectDialog, run_batch_analyze

        dialog = ModelSelectDialog(self.winfo_toplevel())
        self.winfo_toplevel().wait_window(dialog)

        if not dialog.selected_model:
            return

        model = dialog.selected_model

        jobs_to_analyze = [self.db.get_job(jid) for jid in list(self._selected_ids)]
        jobs_to_analyze = [j for j in jobs_to_analyze if j]

        # Only analyze jobs that have a description
        jobs_with_desc = []
        for job in jobs_to_analyze:
            jd = self.db.get_job_description_by_job_id(job.id)
            if jd and jd.content:
                jobs_with_desc.append(job)

        if not jobs_with_desc:
            messagebox.showinfo("Hinweis", "Keine Stellen mit vorhandener Beschreibung ausgewaehlt.\nBitte zuerst 'Beschreibung abrufen' klicken.")
            return

        def on_complete(success, fail):
            self._refresh()

        run_batch_analyze(self.winfo_toplevel(), self.db, jobs_with_desc, default_resume,
                         model=model, on_complete=on_complete)

    # ------------------------------------------------------------------
    # Detail panel
    # ------------------------------------------------------------------
    def _show_detail(self, job):
        """Show job detail panel with cover letter editor and match results."""
        # Hide list, show detail
        self.list_container.pack_forget()
        self.detail_container.pack(fill="both", expand=True)

        # Clear previous content
        for w in self.detail_container.winfo_children():
            w.destroy()

        # Header with back button
        header = ctk.CTkFrame(self.detail_container, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(PAD_LG, PAD_MD))

        ctk.CTkButton(
            header, text="‹ Zurück", width=82, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._show_list,
        ).pack(side="left")

        def show_actions():
            if hasattr(header, "actions_menu"):
                header.actions_menu.destroy()
            header.actions_menu = self._show_actions(actions, [
                ("Bearbeiten", self._edit_job, True),
                ("Löschen", self._delete_job, True),
            ])

        actions = ctk.CTkButton(
            header, text="Mehr  ▾", width=82, height=34, fg_color=CLR_SURFACE,
            hover_color=CLR_BORDER, command=show_actions,
        )
        actions.pack(side="right")

        ctk.CTkLabel(
            header, text=f"{job.company} - {job.title}",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(side="left", padx=PAD_LG)

        # Info card
        info_card = ctk.CTkFrame(self.detail_container, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        info_card.pack(fill="x", padx=PAD_LG, pady=(0, PAD_MD))

        info_items = [
            ("Status:", job.status or "-"),
            ("Standort:", job.location or "-"),
            ("Gehalt:", job.salary or "-"),
            ("Sprache:", job.jd_language or "-"),
            ("Score:", str(job.match_score) if job.match_score is not None else "-"),
            ("Bewertung:", job.verdict or "-"),
        ]

        info_grid = ctk.CTkFrame(info_card, fg_color="transparent")
        info_grid.pack(fill="x", padx=PAD_LG, pady=PAD_MD)

        for i, (label, value) in enumerate(info_items):
            row_idx = i // 3
            col_idx = (i % 3) * 2

            ctk.CTkLabel(
                info_grid, text=label,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL, weight="bold"),
                text_color=CLR_TEXT_MUTED,
            ).grid(row=row_idx, column=col_idx, sticky="w", padx=(0, PAD_XS), pady=PAD_XS)

            ctk.CTkLabel(
                info_grid, text=value,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                text_color=CLR_TEXT,
            ).grid(row=row_idx, column=col_idx + 1, sticky="w", padx=(0, PAD_LG), pady=PAD_XS)

        # Notebook-like tabs for detail sections
        tab_frame = ctk.CTkFrame(self.detail_container, fg_color="transparent")
        tab_frame.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))

        # Tab buttons
        btn_frame = ctk.CTkFrame(tab_frame, fg_color="transparent")
        btn_frame.pack(fill="x", pady=(0, PAD_SM))

        self._detail_tabs = {}
        self._current_detail_tab = None

        tab_items = [
            ("job_description", "Stellenbeschreibung"),
            ("match_result", "Passungsanalyse"),
            ("cover_letter", "Anschreiben"),
        ]

        for key, label in tab_items:
            btn = ctk.CTkButton(
                btn_frame, text=label, width=120, height=34,
                corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
                font=ctk.CTkFont(size=FONT_SMALL),
                command=lambda k=key: self._show_detail_tab(k, job),
            )
            btn.pack(side="left", padx=PAD_XS)
            self._detail_tabs[key] = btn

        # Tab content container
        self._detail_content = ctk.CTkFrame(tab_frame, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        self._detail_content.pack(fill="both", expand=True)

        self._show_detail_tab("job_description", job)

    def _show_detail_tab(self, tab_key, job):
        """Switch detail tab content."""
        # Update button states
        for key, btn in self._detail_tabs.items():
            if key == tab_key:
                btn.configure(fg_color=CLR_PRIMARY)
            else:
                btn.configure(fg_color=CLR_SURFACE)

        # Clear content
        for w in self._detail_content.winfo_children():
            w.destroy()

        self._current_detail_tab = tab_key

        if tab_key == "cover_letter":
            self._show_cover_letter_tab(job)
        elif tab_key == "match_result":
            self._show_match_result_tab(job)
        elif tab_key == "job_description":
            self._show_job_description_tab(job)

    def _show_cover_letter_tab(self, job):
        """Show cover letter editor for this job."""
        from models import CoverLetter

        header = ctk.CTkFrame(self._detail_content, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(PAD_LG, PAD_SM))

        ctk.CTkLabel(
            header, text="Anschreiben",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(side="left")

        # Load existing cover letter
        cls = self.db.get_cover_letters_by_job_id(job.id)
        cl = cls[0] if cls else None

        # Buttons
        btn_frame = ctk.CTkFrame(header, fg_color="transparent")
        btn_frame.pack(side="right")

        save_btn = ctk.CTkButton(
            btn_frame, text="Speichern", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=lambda: self._save_cover_letter(job, editor, status_lbl),
        )
        save_btn.pack(side="left", padx=PAD_XS)

        export_btn = ctk.CTkButton(
            btn_frame, text="Exportieren", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_SUCCESS,
            hover_color=CLR_SUCCESS_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=lambda: self._export_cover_letter(job, editor),
        )
        export_btn.pack(side="left", padx=PAD_XS)

        # Status
        status_lbl = ctk.CTkLabel(
            header, text="",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_TEXT_MUTED,
        )
        status_lbl.pack(side="right", padx=PAD_MD)

        # Editor
        editor = ctk.CTkTextbox(
            self._detail_content, font=ctk.CTkFont(family="Consolas", size=FONT_BODY),
            wrap="word", fg_color=CLR_CARD_ALT, corner_radius=RADIUS_MD,
        )
        editor.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))

        if cl and cl.content:
            editor.insert("1.0", cl.content)
            status_lbl.configure(text="Gespeichert", text_color=CLR_SUCCESS)
        else:
            editor.insert("1.0", "Anschreiben hier eingeben...\n\n"
                         "Tipp: Schreiben Sie ein individuelles Anschreiben fuer diese Stelle.")
            editor.configure(text_color=CLR_TEXT_MUTED)

    def _save_cover_letter(self, job, editor, status_lbl):
        """Save cover letter for this job."""
        content = editor.get("1.0", "end-1c").strip()
        if not content or content.startswith("Anschreiben hier eingeben"):
            status_lbl.configure(text="Inhalt ist leer", text_color=CLR_DANGER)
            return

        from models import CoverLetter
        from datetime import datetime

        cls = self.db.get_cover_letters_by_job_id(job.id)
        cl = cls[0] if cls else CoverLetter(job_id=job.id, content=content)

        cl.content = content
        cl.updated_at = datetime.now().isoformat()

        if cl.id:
            self.db.update_cover_letter(cl)
        else:
            self.db.add_cover_letter(cl)

        status_lbl.configure(text="Gespeichert", text_color=CLR_SUCCESS)

    def _export_cover_letter(self, job, editor):
        """Export cover letter as txt file."""
        from tkinter import filedialog

        content = editor.get("1.0", "end-1c").strip()
        if not content:
            return

        filepath = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
            initialfile=f"anschreiben_{job.company}_{job.title}.txt",
        )
        if filepath:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            from CTkMessagebox import CTkMessagebox
            CTkMessagebox(title="Export", message=f"Exportiert nach:\n{filepath}", icon="info").get()

    def _show_match_result_tab(self, job):
        """Show match analysis results for this job."""
        mr = self.db.get_latest_match_result(job.id)

        if not mr:
            ctk.CTkLabel(
                self._detail_content,
                text="Noch keine Passungsanalyse durchgefuehrt.\n"
                     "Die Analyse wird automatisch beim LinkedIn-Import gestartet.",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                text_color=CLR_TEXT_MUTED, justify="center",
            ).pack(pady=60)
            return

        # Reuse match result display
        from ui.match_result import MatchResultPanel
        import json

        # Reconstruct result dict from MatchResult
        result = {
            "composite_score": mr.composite_score,
            "grade": mr.grade,
            "overall_reason": "",
            "dimensions": {
                "tech": {"score": mr.tech_score, "reason": "", "matched": [], "missing": []},
                "experience": {"score": mr.experience_score, "reason": "", "required": None, "actual": None},
                "education": {"score": mr.education_score, "reason": ""},
                "location": {"score": mr.location_score, "reason": ""},
                "salary": {"score": mr.salary_score, "reason": ""},
            },
            "matched_skills": json.loads(mr.matched_skills) if mr.matched_skills else [],
            "missing_skills": json.loads(mr.missing_skills) if mr.missing_skills else [],
            "strengths": [],
            "weaknesses": [],
            "must_have_missing": [],
            "requirements_analysis": json.loads(mr.requirement_matches_json) if mr.requirement_matches_json else [],
            "overall_confidence": mr.confidence or "low",
            "overall_risk": json.loads(mr.risk_points_json) if mr.risk_points_json else [],
            "llm_enhanced": bool(mr.llm_enhanced),
        }

        panel = MatchResultPanel(self._detail_content)
        panel.display_result(result)
        panel.pack(fill="both", expand=True, padx=PAD_LG, pady=PAD_LG)

    def _show_job_description_tab(self, job):
        """Show job description for this job."""
        jd = self.db.get_job_description_by_job_id(job.id)

        if not jd or not jd.content:
            ctk.CTkLabel(
                self._detail_content,
                text="Keine Stellenbeschreibung vorhanden.\n"
                     "Die Beschreibung wird automatisch beim LinkedIn-Import abgerufen.",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                text_color=CLR_TEXT_MUTED, justify="center",
            ).pack(pady=60)
            return

        # Language badge
        if jd.detected_language:
            lang_frame = ctk.CTkFrame(self._detail_content, fg_color="transparent")
            lang_frame.pack(fill="x", padx=PAD_LG, pady=(PAD_LG, 0))
            ctk.CTkLabel(
                lang_frame, text=f"Sprache: {jd.detected_language.upper()}",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL, weight="bold"),
                text_color=CLR_PRIMARY,
            ).pack(side="left")

        # Description text
        editor = ctk.CTkTextbox(
            self._detail_content, font=ctk.CTkFont(family="Consolas", size=FONT_BODY),
            wrap="word", fg_color=CLR_CARD_ALT, corner_radius=RADIUS_MD,
        )
        editor.pack(fill="both", expand=True, padx=PAD_LG, pady=PAD_LG)
        editor.insert("1.0", jd.content)
        editor.configure(state="disabled")

    # ------------------------------------------------------------------
    # View toggle
    # ------------------------------------------------------------------
    def _show_form(self, job_id=None):
        self.list_container.pack_forget()
        self.detail_container.pack_forget()
        self.form.load_job(job_id)
        self.form.pack(fill="both", expand=True)

    def _show_list(self):
        self.form.pack_forget()
        self.detail_container.pack_forget()
        # Clear selection before showing list to avoid re-selecting
        self.selected_job = None
        self.list_container.pack(fill="both", expand=True)
        self._refresh()

    def _on_form_save(self):
        self._show_list()

    # ------------------------------------------------------------------
    # Toolbar actions
    # ------------------------------------------------------------------
    def _add_job(self):
        self._show_form()

    def _edit_job(self):
        if self.selected_job:
            self._show_form(job_id=self.selected_job.id)

    def _delete_job(self):
        if not self.selected_job:
            return
        answer = messagebox.askyesno(
            "Loeschen bestaetigen",
            f"Moechten Sie {self.selected_job.company} - {self.selected_job.title} wirklich loeschen?",
        )
        if answer:
            self.db.delete_job(self.selected_job.id)
            self._selected_ids.discard(self.selected_job.id)
            self._update_batch_ui()
            self._show_list()

    def _export_excel(self):
        filepath = filedialog.asksaveasfilename(
            title="Excel exportieren",
            defaultextension=".xlsx",
            filetypes=[("Excel-Dateien", "*.xlsx"), ("Alle Dateien", "*.*")],
            initialfile="Bewerbungen.xlsx",
        )
        if not filepath:
            return

        try:
            jobs = self.displayed_jobs
            if not jobs:
                CTkMessagebox(title="Export", message="Keine exportierbaren Stelleneintraege", icon="warning").get()
                return
            cl_map = self.db.get_all_cover_letters()
            jd_map = self.db.get_all_job_descriptions()
            export_to_excel(jobs, cl_map, jd_map, filepath)
            CTkMessagebox(title="Export erfolgreich", message=f"{len(jobs)} Eintraege exportiert nach:\n{filepath}", icon="info").get()
        except Exception as e:
            CTkMessagebox(title="Export fehlgeschlagen", message=f"Fehler beim Exportieren:\n{e}", icon="cancel").get()
