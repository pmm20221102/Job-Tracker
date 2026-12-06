"""Left sidebar navigation."""
import customtkinter as ctk
from ui.theme import (
    CLR_CARD, CLR_SURFACE, CLR_TEXT, CLR_TEXT_SEC, CLR_PRIMARY_DIM,
    FONT_HEADING, FONT_BODY,
    PAD_SM, PAD_LG, RADIUS_MD,
)


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, on_navigate):
        super().__init__(master, width=172, corner_radius=0, fg_color=CLR_CARD)
        self.pack_propagate(False)
        self.on_navigate = on_navigate
        self.active_btn = None

        # Logo / Title
        title = ctk.CTkLabel(
            self, text="JobTracker",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
            text_color=CLR_TEXT,
        )
        title.pack(pady=(24, 22), padx=PAD_LG, anchor="w")

        self.buttons = {}
        items = [
            ("jobs", "Stellenangebote"),
            ("linkedin_search", "LinkedIn-Suche"),
            ("resume", "Lebenslauf"),
        ]
        for key, label in items:
            btn = ctk.CTkButton(
                self, text=label, anchor="w", height=38,
                corner_radius=RADIUS_MD, fg_color="transparent",
                text_color=CLR_TEXT_SEC, hover_color=CLR_SURFACE,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
                command=lambda k=key: self._navigate(k),
            )
            btn.pack(fill="x", padx=PAD_SM, pady=3)
            self.buttons[key] = btn

    def _navigate(self, key):
        if self.active_btn:
            self.buttons[self.active_btn].configure(
                fg_color="transparent", text_color=CLR_TEXT_SEC,
            )
        self.buttons[key].configure(
            fg_color=CLR_PRIMARY_DIM, text_color=CLR_TEXT,
        )
        self.active_btn = key
        self.on_navigate(key)

    def set_default(self):
        self._navigate("jobs")
