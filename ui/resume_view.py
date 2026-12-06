"""Resume management page - upload, view, and manage resumes."""

import customtkinter as ctk
from tkinter import filedialog
from pathlib import Path
from models import Resume
from resume_matcher import parse_resume_file
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_CARD_ALT, CLR_SURFACE,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_BORDER, CLR_SUCCESS,
    CLR_DANGER, CLR_DANGER_HOVER,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_TITLE, FONT_HEADING, FONT_BODY, FONT_SMALL, FONT_CAPTION,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG, PAD_XL,
    RADIUS_MD, RADIUS_LG,
)


class ResumeView(ctk.CTkFrame):
    """Resume management view."""

    def __init__(self, master, db_module):
        super().__init__(master, fg_color="transparent")
        self.db = db_module

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(20, PAD_MD))
        ctk.CTkLabel(
            header, text="Lebenslauf",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        ).pack(side="left")

        # Upload section
        upload_card = ctk.CTkFrame(self, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        upload_card.pack(fill="x", padx=PAD_LG, pady=(0, PAD_LG))

        ctk.CTkLabel(
            upload_card, text="Lebenslauf hinzufügen",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(anchor="w", padx=PAD_LG, pady=(PAD_LG, PAD_SM))

        ctk.CTkLabel(
            upload_card,
            text="PDF oder TXT · Neue Lebensläufe werden als Standard verwendet.",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
            text_color=CLR_TEXT_SEC, justify="left",
        ).pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))

        # File selection
        file_frame = ctk.CTkFrame(upload_card, fg_color="transparent")
        file_frame.pack(fill="x", padx=PAD_LG, pady=(0, PAD_MD))

        self.file_label = ctk.CTkLabel(
            file_frame, text="Keine Datei ausgewählt",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_MUTED,
        )
        self.file_label.pack(side="left")

        self.select_btn = ctk.CTkButton(
            file_frame, text="Datei wählen", width=108, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            hover_color=CLR_BORDER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._select_file,
        )
        self.upload_btn = ctk.CTkButton(
            file_frame, text="Speichern", width=98, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL, weight="bold"),
            command=self._upload_resume, state="disabled",
        )
        self.upload_btn.pack(side="right")
        self.select_btn.pack(side="right", padx=(0, PAD_SM))

        # Status
        self.status_label = ctk.CTkLabel(
            upload_card, text="",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_TEXT_MUTED,
        )
        self.status_label.pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))

        # Current resume section
        self.current_card = ctk.CTkFrame(self, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        self.current_card.pack(fill="x", padx=PAD_LG, pady=(0, PAD_LG))

        ctk.CTkLabel(
            self.current_card, text="Aktueller Standard-Lebenslauf",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(anchor="w", padx=PAD_LG, pady=(PAD_LG, PAD_SM))

        self.current_info = ctk.CTkLabel(
            self.current_card, text="Kein Lebenslauf hochgeladen",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_MUTED, wraplength=600,
        )
        self.current_info.pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))

        # All resumes list
        self.resumes_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.resumes_frame.pack(fill="both", expand=True, padx=PAD_LG, pady=(0, PAD_LG))

        ctk.CTkLabel(
            self.resumes_frame, text="Gespeicherte Lebensläufe",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(anchor="w", pady=(0, PAD_MD))

        self.list_frame = ctk.CTkFrame(self.resumes_frame, fg_color="transparent")
        self.list_frame.pack(fill="both", expand=True)

        # State
        self.selected_file_path = None
        self.selected_file_text = None

        self._refresh()

    def _refresh(self):
        """Refresh the resume list."""
        for w in self.list_frame.winfo_children():
            w.destroy()

        resumes = self.db.get_all_resumes()
        default = self.db.get_default_resume()

        if default:
            info_text = f"Datei: {default.file_name}"
            if default.detected_language:
                info_text += f" | Sprache: {default.detected_language}"
            info_text += f"\nHochgeladen: {default.created_at[:10] if default.created_at else '-'}"
            self.current_info.configure(text=info_text, text_color=CLR_TEXT)
        else:
            self.current_info.configure(
                text="Kein Lebenslauf hochgeladen. Bitte laden Sie einen Lebenslauf hoch.",
                text_color=CLR_TEXT_MUTED,
            )

        if not resumes:
            ctk.CTkLabel(
                self.list_frame,
                text="Noch keine Lebenslaeufe gespeichert.",
                text_color=CLR_TEXT_MUTED,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            ).pack(pady=PAD_LG)
            return

        for resume in resumes:
            row = ctk.CTkFrame(self.list_frame, fg_color=CLR_CARD, corner_radius=RADIUS_MD)
            row.pack(fill="x", pady=PAD_XS)

            is_default = " (Standard)" if resume.is_default else ""
            ctk.CTkLabel(
                row, text=f"{resume.file_name}{is_default}",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                text_color=CLR_TEXT if resume.is_default else CLR_TEXT_SEC,
            ).pack(side="left", padx=PAD_MD, pady=PAD_SM)

            if resume.detected_language:
                ctk.CTkLabel(
                    row, text=resume.detected_language,
                    font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                    text_color=CLR_TEXT_MUTED,
                ).pack(side="left", padx=PAD_MD)

            if not resume.is_default:
                ctk.CTkButton(
                    row, text="Als Standard setzen", width=120, height=30,
                    corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
                    hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
                    command=lambda r=resume: self._set_default(r),
                ).pack(side="right", padx=PAD_SM)

            ctk.CTkButton(
                row, text="Loeschen", width=80, height=30,
                corner_radius=RADIUS_MD, fg_color=CLR_DANGER,
                hover_color=CLR_DANGER_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
                command=lambda r=resume: self._delete_resume(r),
            ).pack(side="right", padx=PAD_SM)

    def _select_file(self):
        """Open file dialog to select resume."""
        filetypes = [("Lebenslauf", "*.pdf *.txt"), ("PDF", "*.pdf"), ("TXT", "*.txt")]
        path = filedialog.askopenfilename(
            title="Lebenslauf auswaehlen", filetypes=filetypes,
        )
        if not path:
            return

        self.selected_file_path = path
        filename = Path(path).name
        self.file_label.configure(text=filename, text_color=CLR_SUCCESS)
        self.upload_btn.configure(state="normal")

        # Extract text for preview
        self.status_label.configure(text="Text wird extrahiert...", text_color=CLR_PRIMARY)
        self.update_idletasks()

        try:
            self.selected_file_text = parse_resume_file(path)
            chars = len(self.selected_file_text)
            self.status_label.configure(
                text=f"Text extrahiert: {chars} Zeichen",
                text_color=CLR_SUCCESS,
            )
        except Exception as e:
            self.selected_file_text = None
            self.status_label.configure(
                text=f"Fehler beim Extrahieren: {e}",
                text_color=CLR_DANGER,
            )
            self.upload_btn.configure(state="disabled")

    def _upload_resume(self):
        """Upload and set as default resume."""
        if not self.selected_file_path or not self.selected_file_text:
            return

        from tkinter import messagebox
        from datetime import datetime

        # Confirm replacement of existing default
        current = self.db.get_default_resume()
        if current:
            answer = messagebox.askyesno(
                "Standard ersetzen",
                f"Es existiert bereits ein Standard-Lebenslauf ({current.file_name}).\n"
                "Moechten Sie diesen ersetzen?",
            )
            if not answer:
                return

        # Detect language
        from automation import detect_language
        lang = detect_language(self.selected_file_text)

        # Create resume
        resume = Resume(
            file_name=Path(self.selected_file_path).name,
            file_path=self.selected_file_path,
            extracted_text=self.selected_file_text,
            detected_language=lang,
            is_default=True,
        )

        resume.id = self.db.add_resume(resume)

        self.status_label.configure(
            text=f"Lebenslauf gespeichert als Standard (Sprache: {lang})",
            text_color=CLR_SUCCESS,
        )

        self._refresh()

    def _set_default(self, resume: Resume):
        """Set a resume as default."""
        resume.is_default = True
        resume.updated_at = datetime.now().isoformat()
        self.db.update_resume(resume)
        self._refresh()

    def _delete_resume(self, resume: Resume):
        """Delete a resume."""
        from tkinter import messagebox

        answer = messagebox.askyesno(
            "Loeschen bestaetigen",
            f"Moechten Sie {resume.file_name} wirklich loeschen?",
        )
        if answer:
            self.db.delete_resume(resume.id)
            self._refresh()
