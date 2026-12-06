"""Job description viewer - scrape from URL or manual edit."""
import threading
import customtkinter as ctk
from CTkMessagebox import CTkMessagebox
from models import JobDescription
from scraper import scrape_job_description
from ui.resume_upload import ResumeUploadDialog
from ui.match_result import MatchResultPanel
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_SURFACE,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_DANGER, CLR_DANGER_HOVER,
    CLR_SUCCESS, CLR_WARNING,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_TITLE, FONT_HEADING, FONT_BODY, FONT_SMALL, FONT_CAPTION,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG,
    RADIUS_MD, RADIUS_LG,
)


class JobDescriptionViewer(ctk.CTkFrame):
    def __init__(self, master, db_module):
        super().__init__(master, fg_color="transparent")
        self.db = db_module
        self.current_job = None
        self.current_jd = None
        self._is_editable = False
        self._showing_match = False

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(PAD_LG, PAD_MD))
        ctk.CTkLabel(
            header, text="Stellenbeschreibung",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        ).pack(side="left")

        self.job_label = ctk.CTkLabel(
            header, text="Bitte waehlen Sie zuerst eine Stelle aus",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
            text_color=CLR_TEXT_MUTED,
        )
        self.job_label.pack(side="left", padx=PAD_LG)

        # Toolbar buttons (right side)
        self.scrape_btn = ctk.CTkButton(
            header, text="Von URL abrufen", width=120, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._scrape, state="disabled",
        )
        self.scrape_btn.pack(side="right", padx=PAD_XS)

        self.match_btn = ctk.CTkButton(
            header, text="Passungsanalyse", width=120, height=34,
            corner_radius=RADIUS_MD, fg_color="#7C3AED", hover_color="#8B5CF6",
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._open_match, state="disabled",
        )
        self.match_btn.pack(side="right", padx=PAD_XS)

        self.edit_btn = ctk.CTkButton(
            header, text="Bearbeiten", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._toggle_edit, state="disabled",
        )
        self.edit_btn.pack(side="right", padx=PAD_XS)

        self.save_btn = ctk.CTkButton(
            header, text="Speichern", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._save, state="disabled",
        )
        self.save_btn.pack(side="right", padx=PAD_XS)

        self.delete_btn = ctk.CTkButton(
            header, text="Loeschen", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_DANGER,
            hover_color=CLR_DANGER_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._delete, state="disabled",
        )
        self.delete_btn.pack(side="right", padx=PAD_XS)

        # Status label
        self.status_label = ctk.CTkLabel(
            header, text="", font=ctk.CTkFont(size=FONT_CAPTION),
            text_color=CLR_WARNING,
        )
        self.status_label.pack(side="right", padx=PAD_MD)

        # Match result panel (hidden by default)
        self.match_panel = MatchResultPanel(self)

        # Text display (initially read-only)
        self.editor = ctk.CTkTextbox(
            self, font=ctk.CTkFont(family="Consolas", size=FONT_BODY),
            wrap="word", fg_color=CLR_CARD, corner_radius=RADIUS_LG,
        )
        self.editor.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))
        self.editor.configure(state="disabled")

    def set_job(self, job):
        self.current_job = job
        self.status_label.configure(text="")
        self._is_editable = False
        self._hide_match_panel()

        if not job:
            self.job_label.configure(text="Bitte waehlen Sie zuerst eine Stelle aus")
            self.editor.configure(state="normal")
            self.editor.delete("1.0", "end")
            self.editor.configure(state="disabled")
            self.save_btn.configure(state="disabled")
            self.scrape_btn.configure(state="disabled")
            self.edit_btn.configure(state="disabled")
            self.delete_btn.configure(state="disabled")
            self.match_btn.configure(state="disabled")
            self.current_jd = None
            return

        self.job_label.configure(text=f"{job.company} — {job.title}")
        self.scrape_btn.configure(state="normal")
        self.save_btn.configure(state="normal")
        self.edit_btn.configure(state="normal")
        self.match_btn.configure(state="normal")

        jd = self.db.get_job_description_by_job_id(job.id)
        self.current_jd = jd

        self.editor.configure(state="normal")
        self.editor.delete("1.0", "end")
        if jd and jd.content:
            self.editor.insert("1.0", jd.content)
            self.delete_btn.configure(state="normal")
            if jd.source == "scraped":
                self.status_label.configure(text="(Abgerufen)", text_color=CLR_PRIMARY)
            else:
                self.status_label.configure(text="(Manuell bearbeitet)", text_color=CLR_TEXT_MUTED)
        else:
            self.editor.configure(state="disabled")
            self.delete_btn.configure(state="disabled")

        self._set_readonly()

    def _scrape(self):
        if not self.current_job or not self.current_job.url:
            CTkMessagebox(title="Warnung", message="Keine URL fuer diese Stelle. Bitte bearbeiten Sie die Stelle.", icon="warning").get()
            return

        self.status_label.configure(text="Wird abgerufen...", text_color=CLR_WARNING)
        self._set_buttons_scraping(True)
        self._hide_match_panel()

        def on_result(content, error):
            self.after(0, lambda: self._on_scrape_done(content, error))

        scrape_job_description(self.current_job.url, on_result)

    def _on_scrape_done(self, content, error):
        self._set_buttons_scraping(False)

        if error:
            self.status_label.configure(text=f"Abruf fehlgeschlagen: {error[:50]}", text_color=CLR_DANGER)
            return

        self.editor.configure(state="normal")
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", content or "(Kein Inhalt abgerufen)")
        self.delete_btn.configure(state="normal")
        self.status_label.configure(text="(Abgerufen)", text_color=CLR_PRIMARY)
        self._set_readonly()

        jd = JobDescription(job_id=self.current_job.id, content=content or "", source="scraped")
        self.db.save_job_description(jd)
        self.current_jd = self.db.get_job_description(self.current_job.id)

    def _toggle_edit(self):
        if self._is_editable:
            self._set_readonly()
        else:
            self._hide_match_panel()
            self._set_editable()

    def _set_editable(self):
        self._is_editable = True
        self.editor.configure(state="normal")
        self.edit_btn.configure(text="Fertig")
        self.status_label.configure(text="(Wird bearbeitet...)", text_color=CLR_WARNING)

    def _set_readonly(self):
        self._is_editable = False
        self.editor.configure(state="disabled")
        self.edit_btn.configure(text="Bearbeiten")

    def _save(self):
        if not self.current_job:
            return
        content = self.editor.get("1.0", "end-1c").strip()
        jd = JobDescription(job_id=self.current_job.id, content=content, source="manual")
        if self.current_jd and self.current_jd.id:
            jd.id = self.current_jd.id
        self.db.save_job_description(jd)
        self.current_jd = self.db.get_job_description(self.current_job.id)
        self.delete_btn.configure(state="normal" if content else "disabled")
        self.status_label.configure(text="(Manuell bearbeitet)", text_color=CLR_TEXT_MUTED)
        self._set_readonly()
        self._hide_match_panel()
        CTkMessagebox(title="Erfolgreich gespeichert", message="Stellenbeschreibung gespeichert", icon="info").get()

    def _delete(self):
        if not self.current_job:
            return
        answer = CTkMessagebox(title="Loeschen bestaetigen", message="Moechten Sie die Stellenbeschreibung wirklich loeschen?", option_1="Yes", option_2="No", icon="question").get()
        if answer:
            if self.current_jd:
                self.db.delete_job_description(self.current_jd.id)
            self.current_jd = None
            self.editor.configure(state="normal")
            self.editor.delete("1.0", "end")
            self.editor.configure(state="disabled")
            self.delete_btn.configure(state="disabled")
            self.status_label.configure(text="")
            self._is_editable = False
            self.edit_btn.configure(text="Bearbeiten")
            self._hide_match_panel()

    def _open_match(self):
        if not self.current_job:
            return

        job_text = ""
        if self.current_jd and self.current_jd.content:
            job_text = self.current_jd.content
        else:
            job_text = self.editor.get("1.0", "end-1c").strip()

        if not job_text:
            CTkMessagebox(title="Hinweis", message="Keine Stellenbeschreibung vorhanden. Bitte abrufen oder manuell eingeben.", icon="warning").get()
            return

        dialog = ResumeUploadDialog(self)
        self.wait_window(dialog)

        resume_text = dialog.resume_text
        model = dialog.selected_model

        if resume_text:
            self._run_match(resume_text, model, job_text)

    def _run_match(self, resume_text: str, model: str = None, job_text: str = ""):
        self.status_label.configure(text="Analyse laeuft...", text_color=CLR_WARNING)
        self.match_btn.configure(state="disabled")
        use_llm = model is not None

        def do_match():
            try:
                self.after(100, lambda: self.status_label.configure(
                    text="Schluesselwoerter werden extrahiert...", text_color=CLR_WARNING))
                from resume_matcher import match_resume_to_job

                self.after(100, lambda: self.status_label.configure(
                    text="Passung wird berechnet...", text_color=CLR_WARNING))
                result = match_resume_to_job(resume_text, job_text, use_llm=use_llm, model=model or "mistral")

                self.after(100, lambda: self.status_label.configure(
                    text="Ergebnis wird gespeichert...", text_color=CLR_WARNING))
                from models import MatchResult
                import json as _json
                mr = MatchResult(
                    job_id=self.current_job.id,
                    resume_text=resume_text[:5000],
                    composite_score=result["composite_score"],
                    grade=result["grade"],
                    tech_score=result["dimensions"]["tech"]["score"],
                    experience_score=result["dimensions"]["experience"]["score"],
                    education_score=result["dimensions"]["education"]["score"],
                    location_score=result["dimensions"]["location"]["score"],
                    salary_score=result["dimensions"]["salary"]["score"],
                    matched_skills=_json.dumps(result.get("matched_skills", []), ensure_ascii=False),
                    missing_skills=_json.dumps(result.get("missing_skills", []), ensure_ascii=False),
                    reasons=_json.dumps(
                        {k: v["reason"] for k, v in result["dimensions"].items()},
                        ensure_ascii=False,
                    ),
                    llm_enhanced=result.get("llm_enhanced", False),
                )
                self.db.save_match_result(mr)

                self.after(100, lambda: self._on_match_done(result))
            except Exception as exc:
                import traceback
                traceback.print_exc()
                err_msg = str(exc)
                self.after(100, lambda m=err_msg: self._on_match_error(m))

        threading.Thread(target=do_match, daemon=True).start()

    def _on_match_done(self, result: dict):
        self.status_label.configure(text="Analyse abgeschlossen", text_color=CLR_SUCCESS)
        self.match_btn.configure(state="normal")
        self._show_match_panel(result)

    def _on_match_error(self, error: str):
        self.status_label.configure(text=f"Analyse fehlgeschlagen: {error[:50]}", text_color=CLR_DANGER)
        self.match_btn.configure(state="normal")

    def _show_match_panel(self, result: dict):
        self._showing_match = True
        self.editor.pack_forget()
        self.match_panel.display_result(result)
        self.match_panel.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))

    def _hide_match_panel(self):
        if self._showing_match:
            self._showing_match = False
            self.match_panel.pack_forget()
            self.editor.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))

    def _set_buttons_scraping(self, scraping):
        state = "disabled" if scraping else "normal"
        self.scrape_btn.configure(state=state)
        self.save_btn.configure(state=state)
        self.edit_btn.configure(state=state)
        self.delete_btn.configure(state="disabled")
