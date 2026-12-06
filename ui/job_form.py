"""Add/Edit job form view."""
import customtkinter as ctk
from models import Job
from CTkMessagebox import CTkMessagebox
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_SURFACE, CLR_BORDER,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_DANGER, CLR_DANGER_HOVER,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_TITLE, FONT_BODY, FONT_SMALL,
    PAD_SM, PAD_MD, PAD_LG, PAD_XL,
    RADIUS_MD, RADIUS_LG,
)


class JobForm(ctk.CTkFrame):
    """Job add/edit form, embedded as a view in the content area."""

    def __init__(self, master, db_module, on_save=None, on_cancel=None):
        super().__init__(master, fg_color="transparent")
        self.db = db_module
        self.on_save = on_save
        self.on_cancel = on_cancel
        self.current_job = None

        # Scrollable content
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=PAD_XL, pady=PAD_LG)

        # Title
        self.title_label = ctk.CTkLabel(
            scroll, text="Neue Stelle",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_TITLE, weight="bold"),
        )
        self.title_label.pack(anchor="w", pady=(0, PAD_LG))

        # Form card
        card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        card.pack(fill="x", pady=(0, PAD_LG))

        fields = [
            ("Firmenname *", "company"),
            ("Position *", "position"),
            ("URL", "url"),
            ("Gehalt", "salary"),
            ("Standort", "location"),
            ("Bewerbungsdatum", "date_applied"),
        ]

        self.entries = {}
        for label, key in fields:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=PAD_LG, pady=PAD_SM)
            ctk.CTkLabel(
                row, text=label,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                width=120, anchor="w", text_color=CLR_TEXT_SEC,
            ).pack(side="left")
            entry = ctk.CTkEntry(
                row, placeholder_text=label.rstrip(" *"), width=380, height=36,
                corner_radius=RADIUS_MD,
            )
            entry.pack(side="left", padx=(PAD_SM, 0))
            self.entries[key] = entry

        # Status dropdown
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=PAD_LG, pady=PAD_SM)
        ctk.CTkLabel(
            row, text="Status",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            width=120, anchor="w", text_color=CLR_TEXT_SEC,
        ).pack(side="left")
        self.status_var = ctk.StringVar(value="Noch nicht beworben")
        ctk.CTkOptionMenu(
            row, variable=self.status_var,
            values=Job.STATUSES, width=380, height=36,
            corner_radius=RADIUS_MD,
        ).pack(side="left", padx=(PAD_SM, 0))

        # Notes
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=PAD_LG, pady=(PAD_SM, PAD_LG))
        ctk.CTkLabel(
            row, text="Notizen",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            width=120, anchor="nw", text_color=CLR_TEXT_SEC,
        ).pack(side="left", pady=(0, 60))
        self.notes_text = ctk.CTkTextbox(row, width=380, height=80, corner_radius=RADIUS_MD)
        self.notes_text.pack(side="left", padx=(PAD_SM, 0))

        # Buttons
        btn_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        btn_frame.pack(fill="x", pady=PAD_MD)

        self.delete_btn = ctk.CTkButton(
            btn_frame, text="Loeschen", width=100, height=38,
            corner_radius=RADIUS_MD, fg_color=CLR_DANGER,
            hover_color=CLR_DANGER_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._delete,
        )

        ctk.CTkButton(
            btn_frame, text="Abbrechen", width=100, height=38,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._cancel,
        ).pack(side="left", padx=(0, PAD_SM))

        ctk.CTkButton(
            btn_frame, text="Speichern", width=100, height=38,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._save,
        ).pack(side="left", padx=PAD_SM)

    # ------------------------------------------------------------------
    def load_job(self, job_id=None):
        for entry in self.entries.values():
            entry.delete(0, "end")
        self.notes_text.delete("1.0", "end")
        self.status_var.set("Noch nicht beworben")

        if job_id:
            self.current_job = self.db.get_job(job_id)
            if self.current_job:
                self.title_label.configure(text="Stelle bearbeiten")
                self.entries["company"].insert(0, self.current_job.company)
                self.entries["position"].insert(0, self.current_job.title)
                self.entries["url"].insert(0, self.current_job.url or "")
                self.entries["salary"].insert(0, self.current_job.salary or "")
                self.entries["location"].insert(0, self.current_job.location or "")
                self.entries["date_applied"].insert(0, self.current_job.applied_date or "")
                self.status_var.set(self.current_job.status)
                if self.current_job.notes:
                    self.notes_text.insert("1.0", self.current_job.notes)
                self.delete_btn.pack(side="left", padx=PAD_SM)
                return
        self.current_job = None
        self.title_label.configure(text="Neue Stelle")
        self.delete_btn.pack_forget()

    # ------------------------------------------------------------------
    def _save(self):
        company = self.entries["company"].get().strip()
        position = self.entries["position"].get().strip()
        if not company or not position:
            CTkMessagebox(title="Fehler", message="Firmenname und duerfen nicht leer sein", icon="cancel").get()
            return

        data = dict(
            company=company,
            title=position,
            url=self.entries["url"].get().strip(),
            status=self.status_var.get(),
            salary=self.entries["salary"].get().strip(),
            location=self.entries["location"].get().strip(),
            applied_date=self.entries["date_applied"].get().strip(),
            notes=self.notes_text.get("1.0", "end-1c").strip(),
        )

        if self.current_job:
            for k, v in data.items():
                setattr(self.current_job, k, v)
            self.db.update_job(self.current_job)
        else:
            self.db.create_job(Job(**data))

        if self.on_save:
            self.on_save()

    def _delete(self):
        if not self.current_job:
            return
        answer = CTkMessagebox.askyesno(
            "Loeschen bestaetigen",
            f"Moechten Sie {self.current_job.company} - {self.current_job.title} wirklich loeschen?",
        )
        if answer:
            self.db.delete_job(self.current_job.id)
            if self.on_save:
                self.on_save()

    def _cancel(self):
        if self.on_cancel:
            self.on_cancel()
