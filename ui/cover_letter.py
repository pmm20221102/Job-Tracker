"""Cover letter editor for the selected job."""
import customtkinter as ctk
from tkinter import filedialog
from CTkMessagebox import CTkMessagebox
from models import CoverLetter
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_SURFACE,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_DANGER, CLR_DANGER_HOVER,
    CLR_SUCCESS, CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_TITLE, FONT_BODY, FONT_SMALL,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG,
    RADIUS_MD, RADIUS_LG,
)


class CoverLetterEditor(ctk.CTkFrame):
    def __init__(self, master, db_module):
        super().__init__(master, fg_color="transparent")
        self.db = db_module
        self.current_job = None
        self.current_cl = None
        self._is_placeholder = True

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(PAD_LG, PAD_MD))
        ctk.CTkLabel(
            header, text="Anschreiben",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        ).pack(side="left")

        self.job_label = ctk.CTkLabel(
            header, text="Bitte waehlen Sie zuerst eine Stelle aus",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
            text_color=CLR_TEXT_MUTED,
        )
        self.job_label.pack(side="left", padx=PAD_LG)

        # Toolbar buttons (right side)
        self.save_btn = ctk.CTkButton(
            header, text="Speichern", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._save, state="disabled",
        )
        self.save_btn.pack(side="right", padx=PAD_XS)

        self.export_btn = ctk.CTkButton(
            header, text="Exportieren (txt)", width=110, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_SUCCESS,
            hover_color="#4ADE80", font=ctk.CTkFont(size=FONT_SMALL),
            command=self._export, state="disabled",
        )
        self.export_btn.pack(side="right", padx=PAD_XS)

        self.new_btn = ctk.CTkButton(
            header, text="Neu", width=80, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._new, state="disabled",
        )
        self.new_btn.pack(side="right", padx=PAD_XS)

        self.delete_btn = ctk.CTkButton(
            header, text="Loeschen", width=90, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_DANGER,
            hover_color=CLR_DANGER_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._delete, state="disabled",
        )
        self.delete_btn.pack(side="right", padx=PAD_XS)

        # Editor
        self.editor = ctk.CTkTextbox(
            self, font=ctk.CTkFont(family="Consolas", size=FONT_BODY),
            wrap="word", fg_color=CLR_CARD, corner_radius=RADIUS_LG,
        )
        self.editor.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))
        self._set_editor_state("disabled")

        self.editor.bind("<FocusIn>", self._on_focus_in)
        self._show_placeholder(True)

    def set_job(self, job):
        self.current_job = job
        if not job:
            self.job_label.configure(text="Bitte waehlen Sie zuerst eine Stelle aus")
            self._clear_editor()
            self._set_buttons(enabled=False)
            self._show_placeholder(True)
            return

        self.job_label.configure(text=f"{job.company} — {job.title}")
        self._set_buttons(enabled=True, has_content=False)

        cls = self.db.get_cover_letters_by_job_id(job.id)
        cl = cls[0] if cls else None
        self.current_cl = cl

        self._set_editor_state("normal")
        self.editor.delete("1.0", "end")
        if cl and cl.content:
            self.editor.insert("1.0", cl.content)
            self._set_buttons(enabled=True, has_content=True)
            self._show_placeholder(False)
        else:
            self._clear_editor()
            self._show_placeholder(True)

    def _save(self):
        if not self.current_job:
            return
        content = self._get_content()
        if not content:
            CTkMessagebox(title="Hinweis", message="Anschreibeninhalt ist leer, kein Speichern noetig.", icon="warning").get()
            return
        cl = CoverLetter(job_id=self.current_job.id, content=content)
        if self.current_cl and self.current_cl.id:
            cl.id = self.current_cl.id
        self.db.save_cover_letter(cl)
        self._set_buttons(enabled=True, has_content=True)
        self._show_placeholder(False)
        CTkMessagebox(title="Erfolgreich gespeichert", message="Anschreiben gespeichert", icon="info").get()

    def _export(self):
        if not self.current_job:
            return
        content = self._get_content()
        if not content:
            return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")],
            initialfile=f"cover_letter_{self.current_job.company}_{self.current_job.title}.txt",
        )
        if filepath:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            CTkMessagebox(title="Export erfolgreich", message=f"Exportiert nach: {filepath}", icon="info").get()

    def _new(self):
        if not self.current_job:
            return
        content = self._get_content()
        if content:
            answer = CTkMessagebox(title="Neues Anschreiben", message="Aktueller Inhalt nicht gespeichert. Wirklich loeschen?", option_1="Yes", option_2="No", icon="question").get()
            if not answer:
                return
        self._clear_editor()
        self._set_editor_state("normal")
        self._show_placeholder(True)

    def _delete(self):
        if not self.current_job:
            return
        answer = CTkMessagebox(title="Loeschen bestaetigen", message="Moechten Sie dieses Anschreiben wirklich loeschen?", option_1="Yes", option_2="No", icon="question").get()
        if answer:
            if self.current_cl:
                self.db.delete_cover_letter(self.current_cl.id)
            self.current_cl = None
            self._clear_editor()
            self._set_buttons(enabled=True, has_content=False)
            self._show_placeholder(True)

    def _get_content(self):
        if self._is_placeholder:
            return ""
        return self.editor.get("1.0", "end-1c").strip()

    def _on_focus_in(self, event=None):
        if self._is_placeholder:
            self._set_editor_state("normal")
            self.editor.delete("1.0", "end")
            self._show_placeholder(False)

    def _set_editor_state(self, state):
        self.editor.configure(state=state)

    def _clear_editor(self):
        self._set_editor_state("normal")
        self.editor.delete("1.0", "end")
        self._set_editor_state("disabled")

    def _set_buttons(self, enabled, has_content=False):
        if not enabled:
            self.save_btn.configure(state="disabled")
            self.export_btn.configure(state="disabled")
            self.new_btn.configure(state="disabled")
            self.delete_btn.configure(state="disabled")
        else:
            self.save_btn.configure(state="normal")
            self.new_btn.configure(state="normal")
            self.export_btn.configure(state="normal" if has_content else "disabled")
            self.delete_btn.configure(state="normal" if has_content else "disabled")

    def _show_placeholder(self, show):
        if show:
            self._is_placeholder = True
            self._set_editor_state("normal")
            self.editor.insert("1.0", "Anschreiben hier eingeben...\n\n"
                               "Tipp: Sie koennen ein individuelles Anschreiben fuer die Stelle verfassen.\n"
                               "Klicken Sie nach Fertigstellung auf Speichern.\n"
                               "Export als txt-Datei moeglich.")
            self.editor.configure(text_color=CLR_TEXT_MUTED)
            self._set_editor_state("disabled")
        else:
            self._is_placeholder = False
            self.editor.configure(text_color=CLR_TEXT)
