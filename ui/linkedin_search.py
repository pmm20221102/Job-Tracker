"""LinkedIn search filters and results table."""

import logging
import threading
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk
from ego_browser import EgoBrowser
from models import Job, JobDescription, ProcessingStatus
from linkedin_searcher import LinkedInSearcher, LinkedInSearchResult
from ui.theme import (
    CLR_BG, CLR_BORDER, CLR_CARD, CLR_CARD_ALT, CLR_SURFACE, CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_PRIMARY_DIM,
    CLR_DANGER, CLR_SUCCESS, CLR_WARNING, CLR_TEXT, CLR_TEXT_SEC,
    FONT_TITLE, FONT_BODY, FONT_SMALL, PAD_XS, PAD_SM, PAD_MD, PAD_LG, RADIUS_MD, RADIUS_LG,
)

logger = logging.getLogger(__name__)

_TIME_FILTERS = {
    "Letzte 24 Std.": "r86400",
    "Letzte Woche": "r604800",
    "Letzter Monat": "r2592000",
    "Jederzeit": "",
}

_SEARCH_ERROR_TEXT = {
    "LinkedIn search returned invalid job data": "LinkedIn hat ungültige Stellendaten geliefert.",
    "LinkedIn search returned an unexpected result": "LinkedIn hat ein unerwartetes Ergebnis geliefert.",
    "LinkedIn search returned malformed job data": "Die LinkedIn-Stellendaten haben ein ungültiges Format.",
    "Could not recognize LinkedIn search results page": "Die LinkedIn-Ergebnisseite wurde nicht erkannt.",
}


class LinkedInSearchView(ctk.CTkFrame):
    def __init__(self, master, db_module, on_import_done=None):
        super().__init__(master, fg_color="transparent")
        self.db = db_module
        self.on_import_done = on_import_done
        self.results: list[LinkedInSearchResult] = []
        self.selected_idx: int | None = None
        self._searching = False
        self._opening_login = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        heading = ctk.CTkFrame(self, fg_color="transparent")
        heading.grid(row=0, column=0, padx=PAD_LG, pady=(20, PAD_MD), sticky="ew")
        ctk.CTkLabel(
            heading, text="LinkedIn-Suche",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        ).pack(side="left")
        self.login_btn = ctk.CTkButton(
            heading, text="Anmelden / Konto wechseln", width=0, height=28,
            fg_color="transparent", hover_color=CLR_SURFACE, text_color=CLR_TEXT_SEC,
            font=ctk.CTkFont(size=FONT_SMALL), command=self._on_login,
        )
        self.login_btn.pack(side="right")

        filters = ctk.CTkFrame(self, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        filters.grid(row=1, column=0, padx=PAD_LG, sticky="ew")
        filters.grid_columnconfigure(0, weight=2)
        filters.grid_columnconfigure(1, weight=1)
        for column, title in enumerate(("Suchbegriff", "Standort", "Zeitraum", "Max. Treffer")):
            ctk.CTkLabel(
                filters, text=title, text_color=CLR_TEXT_SEC,
                font=ctk.CTkFont(size=FONT_SMALL),
            ).grid(row=0, column=column, padx=(PAD_SM, 0), pady=(PAD_XS, 0), sticky="w")

        self.keyword_var = ctk.StringVar()
        self.location_var = ctk.StringVar()
        self.keyword_entry = ctk.CTkEntry(
            filters, textvariable=self.keyword_var, width=110, height=32,
            fg_color=CLR_BG, border_color=CLR_BORDER,
        )
        self.location_entry = ctk.CTkEntry(
            filters, textvariable=self.location_var, width=95, height=32,
            fg_color=CLR_BG, border_color=CLR_BORDER,
        )
        self.time_var = ctk.StringVar(value="Letzter Monat")
        time_menu = ctk.CTkOptionMenu(
            filters, variable=self.time_var, values=list(_TIME_FILTERS),
            width=124, height=32, dynamic_resizing=False,
            fg_color=CLR_SURFACE, button_color=CLR_SURFACE, button_hover_color=CLR_BORDER,
        )
        self.count_var = ctk.StringVar(value="50")
        count_menu = ctk.CTkOptionMenu(
            filters, variable=self.count_var, values=["25", "50", "100"],
            width=65, height=32, dynamic_resizing=False,
            fg_color=CLR_SURFACE, button_color=CLR_SURFACE, button_hover_color=CLR_BORDER,
        )
        self.search_btn = ctk.CTkButton(
            filters, text="Suchen", width=86, height=32, corner_radius=RADIUS_MD,
            fg_color=CLR_PRIMARY, hover_color=CLR_PRIMARY_HOVER,
            font=ctk.CTkFont(size=FONT_SMALL, weight="bold"), command=self._on_search,
        )
        for column, control in enumerate((
            self.keyword_entry, self.location_entry, time_menu, count_menu, self.search_btn,
        )):
            control.grid(row=1, column=column, padx=(PAD_SM, 0), pady=(0, PAD_SM), sticky="ew")
        self.search_btn.grid_configure(padx=PAD_SM)
        self.keyword_entry.bind("<Return>", lambda event: self._on_search())
        self.location_entry.bind("<Return>", lambda event: self._on_search())

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.grid(row=2, column=0, padx=PAD_LG, pady=PAD_SM, sticky="ew")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "LinkedIn.TMenubutton", background=CLR_SURFACE, foreground=CLR_TEXT,
            bordercolor=CLR_BORDER, lightcolor=CLR_SURFACE, darkcolor=CLR_SURFACE,
            arrowcolor=CLR_TEXT, padding=(9, 6), font=("Segoe UI", 10),
        )
        style.map(
            "LinkedIn.TMenubutton", background=[("active", CLR_BORDER)],
            foreground=[("disabled", CLR_TEXT_SEC)],
        )
        self.import_btn = ttk.Menubutton(toolbar, text="Importieren", style="LinkedIn.TMenubutton")
        self.import_menu = tk.Menu(
            self.import_btn, tearoff=False, background=CLR_CARD, foreground=CLR_TEXT,
            activebackground=CLR_PRIMARY_DIM, activeforeground=CLR_TEXT,
        )
        self.import_menu.add_command(label="Ausgewählte Stelle", command=self._on_import)
        self.import_menu.add_command(label="Alle Treffer", command=self._on_import_all)
        self.import_btn.configure(menu=self.import_menu)
        self.import_btn.pack(side="right")
        self.status_label = ctk.CTkLabel(
            toolbar, text="Suchbegriff eingeben, um zu starten.",
            font=ctk.CTkFont(size=FONT_SMALL), text_color=CLR_TEXT_SEC,
            anchor="w", justify="left", wraplength=400,
        )
        self.status_label.pack(side="left", fill="x", expand=True, padx=(0, PAD_SM))

        table = ctk.CTkFrame(self, fg_color="transparent")
        table.grid(row=3, column=0, padx=PAD_LG, pady=(0, PAD_LG), sticky="nsew")
        table.grid_columnconfigure(0, weight=1)
        table.grid_rowconfigure(0, weight=1)
        self.location_font = ctk.CTkFont(family="Segoe UI", size=FONT_BODY)
        style.configure(
            "LinkedIn.Treeview", background=CLR_CARD, fieldbackground=CLR_CARD,
            foreground=CLR_TEXT_SEC, font=self.location_font, borderwidth=1,
            bordercolor=CLR_BORDER, lightcolor=CLR_BORDER, darkcolor=CLR_BORDER,
            focuscolor=CLR_BORDER, relief="flat",
            rowheight=self.location_font.metrics("linespace") + 16,
        )
        style.configure(
            "LinkedIn.Treeview.Heading", background=CLR_CARD_ALT, foreground=CLR_TEXT_SEC,
            bordercolor=CLR_CARD_ALT, lightcolor=CLR_CARD_ALT, darkcolor=CLR_CARD_ALT,
            padding=(6, 8), font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "LinkedIn.Treeview", background=[("selected", CLR_PRIMARY_DIM)],
            foreground=[("selected", CLR_TEXT)],
        )
        style.map("LinkedIn.Treeview.Heading", background=[("active", CLR_CARD_ALT)])
        columns = (
            ("title", "Stelle", 240, 110),
            ("location", "Standort", 155, 125),
            ("company", "Unternehmen", 170, 105),
            ("posted", "Veröffentlicht", 105, 100),
        )
        self.results_tree = ttk.Treeview(
            table, style="LinkedIn.Treeview", show="headings", selectmode="browse",
            columns=[column for column, *_ in columns],
        )
        for column, title, width, minimum in columns:
            self.results_tree.heading(column, text=title, anchor="w")
            self.results_tree.column(column, width=width, minwidth=minimum, stretch=True)
        self.results_tree.grid(row=0, column=0, sticky="nsew")

        vertical = ctk.CTkScrollbar(
            table, width=12, command=self.results_tree.yview, button_color=CLR_BORDER,
            button_hover_color=CLR_TEXT_SEC,
        )
        horizontal = ctk.CTkScrollbar(
            table, orientation="horizontal", height=12, command=self.results_tree.xview,
            button_color=CLR_BORDER, button_hover_color=CLR_TEXT_SEC,
        )
        vertical.grid(row=0, column=1, sticky="ns", padx=(3, 0))
        horizontal.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        self.results_tree.configure(
            yscrollcommand=lambda first, last: self._update_scrollbar(vertical, first, last),
            xscrollcommand=lambda first, last: self._update_scrollbar(horizontal, first, last),
        )
        self.results_tree.bind("<<TreeviewSelect>>", self._on_result_selection)
        toolbar.bind("<Configure>", self._wrap_status)
        self._update_import_menu()

    @staticmethod
    def _update_scrollbar(scrollbar, first, last):
        scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scrollbar.grid_remove()
        else:
            scrollbar.grid()

    def _wrap_status(self, event):
        available = self._reverse_widget_scaling(event.width - self.import_btn.winfo_reqwidth())
        self.status_label.configure(wraplength=max(1, available - PAD_SM))

    def _show_error(self, message: str):
        message = _SEARCH_ERROR_TEXT.get(message, message)
        self.status_label.configure(text=f"Fehler – {message}", text_color=CLR_DANGER)

    def _on_search(self):
        if self._searching or self._opening_login:
            return

        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.status_label.configure(text="Bitte einen Suchbegriff eingeben.", text_color=CLR_DANGER)
            return

        self._searching = True
        self.results = []
        self._render_results()
        self.search_btn.configure(state="disabled")
        self.login_btn.configure(state="disabled")
        self.status_label.configure(text="LinkedIn wird durchsucht …", text_color=CLR_TEXT_SEC)

        location = self.location_var.get().strip()
        max_results = int(self.count_var.get())
        time_filter = self._get_time_filter()

        thread = threading.Thread(
            target=self._search_thread,
            args=(keyword, location, max_results, time_filter),
            daemon=True,
        )
        thread.start()

    def _on_login(self):
        if self._searching or self._opening_login:
            return
        self._opening_login = True
        self.results = []
        self._render_results()
        for button in (self.login_btn, self.search_btn):
            button.configure(state="disabled")
        self.status_label.configure(text="LinkedIn wird in ego lite geöffnet …", text_color=CLR_TEXT_SEC)
        threading.Thread(target=self._open_login, daemon=True).start()

    def _open_login(self):
        try:
            EgoBrowser().open_linkedin_login()
        except Exception as exc:
            self.after(0, self._on_login_done, str(exc))
        else:
            self.after(0, self._on_login_done, None)

    def _on_login_done(self, error):
        self._opening_login = False
        self.login_btn.configure(state="normal")
        self.search_btn.configure(state="normal")
        if error:
            self._show_error(error)
        else:
            self.status_label.configure(
                text="In ego lite anmelden oder das Konto wechseln und danach erneut suchen.",
                text_color=CLR_TEXT_SEC,
            )

    def _get_time_filter(self) -> str:
        return _TIME_FILTERS.get(self.time_var.get(), "r2592000")

    def _search_thread(self, keyword: str, location: str, max_results: int, time_filter: str):
        try:
            results = LinkedInSearcher().search(
                keyword, location, max_results=max_results, time_filter=time_filter,
            )
            self.after(0, self._on_search_done, results, None)
        except Exception as e:
            logger.exception("LinkedIn search failed")
            self.after(0, self._on_search_done, [], str(e))

    def _on_search_done(self, results: list[LinkedInSearchResult], error: str | None):
        self._searching = False
        self.search_btn.configure(state="normal")
        self.login_btn.configure(state="normal")

        if error:
            self._show_error(error)
            return

        self.results = results
        self._render_results()

        count = len(results)
        if count:
            self.status_label.configure(text=f"{count} Treffer", text_color=CLR_TEXT_SEC)
        else:
            self.status_label.configure(
                text="Keine Treffer. Suchbegriff oder Filter ändern.", text_color=CLR_TEXT_SEC,
            )

    def _render_results(self):
        children = self.results_tree.get_children()
        if children:
            self.results_tree.delete(*children)
        self.selected_idx = None
        columns = ("title", "location", "company")
        if any(result.posted for result in self.results):
            columns += ("posted",)
        self.results_tree.configure(displaycolumns=columns)

        location_width = max(
            (self.location_font.measure(result.location or "—") + 16 for result in self.results),
            default=0,
        )
        self.results_tree.column(
            "location", width=max(155, location_width), minwidth=max(125, location_width),
        )
        for idx, result in enumerate(self.results):
            self.results_tree.insert(
                "", "end", iid=str(idx),
                values=(result.title, result.location or "—", result.company, result.posted or "—"),
            )
        self._update_import_menu()

    def _on_result_selection(self, event):
        selection = self.results_tree.selection()
        if selection:
            self._select(int(selection[0]))
        else:
            self.selected_idx = None
            self._update_import_menu()

    def _select(self, idx: int):
        if idx < 0 or idx >= len(self.results):
            return
        self.selected_idx = idx
        if self.results_tree.selection() != (str(idx),):
            self.results_tree.selection_set(str(idx))
        self._update_import_menu()

    def _update_import_menu(self):
        self.import_btn.state(["!disabled"] if self.results else ["disabled"])
        self.import_menu.entryconfigure(0, state="normal" if self.selected_idx is not None else "disabled")
        self.import_menu.entryconfigure(1, state="normal" if self.results else "disabled")

    def _on_import(self):
        if self.selected_idx is None or self.selected_idx >= len(self.results):
            return
        result = self.results[self.selected_idx]
        self._import_with_automation([result])

    def _on_import_all(self):
        self._import_with_automation(self.results)

    def _import_with_automation(self, results: list):
        """Save selected results and pass newly imported jobs to the batch workflow."""
        imported_jobs = []
        skipped = 0

        for result in results:
            if result.url:
                existing = self.db.get_job_by_url(result.url)
                if existing:
                    skipped += 1
                    continue

            job = Job(
                company=result.company,
                title=result.title,
                url=result.url or None,
                location=result.location or None,
                source="linkedin",
                processing_status=ProcessingStatus.IMPORTED.value,
            )
            job_id = self.db.add_job(job)
            job.id = job_id

            if result.description:
                jd = JobDescription(
                    job_id=job_id,
                    content=result.description,
                    source_url=result.url or None,
                    source="linkedin",
                )
                self.db.add_job_description(jd)

            imported_jobs.append(job)

        count = len(imported_jobs)
        msg = "1 Stelle importiert" if count == 1 else f"{count} Stellen importiert"
        if skipped:
            msg += f" · {skipped} bereits vorhanden"
        self.status_label.configure(text=msg, text_color=CLR_SUCCESS)

        # Check for default resume
        default_resume = self.db.get_default_resume()
        if not default_resume:
            self.status_label.configure(
                text=msg + " · Für die Passungsanalyse einen Lebenslauf hochladen.",
                text_color=CLR_WARNING,
            )

        if self.on_import_done:
            self.on_import_done(imported_jobs)
