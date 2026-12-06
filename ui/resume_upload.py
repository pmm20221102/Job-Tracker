"""Resume upload dialog - select PDF/TXT and extract text."""
import customtkinter as ctk
from tkinter import filedialog
from pathlib import Path
from ui.theme import (
    CLR_BG, CLR_CARD, CLR_SURFACE,
    CLR_PRIMARY, CLR_PRIMARY_HOVER, CLR_SUCCESS,
    CLR_DANGER, CLR_WARNING,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_HEADING, FONT_BODY, FONT_SMALL, FONT_CAPTION,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG, PAD_XL,
    RADIUS_MD, RADIUS_LG,
)


def _scan_ollama_models() -> list[str]:
    try:
        import requests as _req
        resp = _req.get("http://localhost:11434/api/tags", timeout=3)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        return [m["name"] for m in models]
    except Exception:
        return []


class ResumeUploadDialog(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Lebenslauf hochladen")
        self.geometry("600x620")
        self.resizable(False, False)
        self.grab_set()

        self.resume_text = None
        self.file_path = None
        self.selected_model = None

        # Main frame
        main = ctk.CTkFrame(self, fg_color=CLR_BG)
        main.pack(fill="both", expand=True, padx=PAD_XL, pady=PAD_XL)

        # Title
        ctk.CTkLabel(
            main, text="Lebenslauf auswaehlen",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
        ).pack(pady=(0, PAD_MD))

        # File selection
        file_frame = ctk.CTkFrame(main, fg_color=CLR_CARD, corner_radius=RADIUS_LG)
        file_frame.pack(fill="x", pady=PAD_SM, padx=PAD_SM)

        self.file_label = ctk.CTkLabel(
            file_frame, text="Keine Datei ausgewaehlt",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_MUTED,
        )
        self.file_label.pack(side="left", padx=PAD_LG, pady=PAD_MD)

        ctk.CTkButton(
            file_frame, text="Datei auswaehlen", width=130, height=34,
            corner_radius=RADIUS_MD, fg_color=CLR_PRIMARY,
            hover_color=CLR_PRIMARY_HOVER, font=ctk.CTkFont(size=FONT_SMALL),
            command=self._select_file,
        ).pack(side="right", padx=PAD_LG, pady=PAD_MD)

        # Model selection
        ctk.CTkLabel(
            main, text="Ollama-Modell (optional, fuer KI-gestuetzte Analyse):",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
        ).pack(anchor="w", padx=PAD_SM, pady=(PAD_MD, PAD_XS))

        model_frame = ctk.CTkFrame(main, fg_color="transparent")
        model_frame.pack(fill="x", pady=PAD_SM, padx=PAD_SM)

        self.use_llm_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            model_frame, text="LLM-Analyse aktivieren",
            variable=self.use_llm_var,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
        ).pack(side="left")

        available_models = _scan_ollama_models()
        if not available_models:
            available_models = ["(Keine Modelle verfuegbar)"]

        self.model_var = ctk.StringVar(value=available_models[0])
        self.model_menu = ctk.CTkOptionMenu(
            model_frame, variable=self.model_var,
            values=available_models, width=200, height=30,
            corner_radius=RADIUS_MD, state="disabled",
        )
        self.model_menu.pack(side="right")

        def _toggle_model(*_args):
            if self.use_llm_var.get():
                self.model_menu.configure(state="normal")
            else:
                self.model_menu.configure(state="disabled")
        self.use_llm_var.trace_add("write", _toggle_model)

        # Preview label
        ctk.CTkLabel(
            main, text="Lebenslauf-Vorschau:",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
        ).pack(anchor="w", padx=PAD_SM, pady=(PAD_MD, PAD_XS))

        # Preview textbox
        self.preview = ctk.CTkTextbox(
            main, font=ctk.CTkFont(family="Consolas", size=FONT_SMALL),
            wrap="word", height=200, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
        )
        self.preview.pack(fill="both", expand=True, padx=PAD_SM)
        self.preview.configure(state="disabled")

        # Buttons
        btn_frame = ctk.CTkFrame(main, fg_color="transparent")
        btn_frame.pack(fill="x", pady=(PAD_MD, 0))

        self.cancel_btn = ctk.CTkButton(
            btn_frame, text="Abbrechen", width=100, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_SURFACE,
            font=ctk.CTkFont(size=FONT_SMALL),
            command=self._cancel,
        )
        self.cancel_btn.pack(side="left")

        self.confirm_btn = ctk.CTkButton(
            btn_frame, text="Analyse starten", width=140, height=36,
            corner_radius=RADIUS_MD, fg_color=CLR_SUCCESS,
            hover_color="#4ADE80", font=ctk.CTkFont(size=FONT_SMALL, weight="bold"),
            state="disabled", command=self._confirm,
        )
        self.confirm_btn.pack(side="right")

        # Status
        self.status_label = ctk.CTkLabel(
            main, text="", font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_WARNING,
        )
        self.status_label.pack(anchor="w", padx=PAD_SM, pady=(PAD_XS, 0))

    def _select_file(self):
        filetypes = [("Lebenslauf", "*.pdf *.txt"), ("PDF", "*.pdf"), ("TXT", "*.txt")]
        path = filedialog.askopenfilename(
            title="Lebenslauf auswaehlen", filetypes=filetypes,
        )
        if not path:
            return

        self.file_path = path
        filename = Path(path).name
        self.file_label.configure(text=filename, text_color=CLR_SUCCESS)

        self.status_label.configure(text="Wird analysiert...", text_color=CLR_WARNING)
        self.update_idletasks()

        try:
            from resume_matcher import parse_resume_file
            text = parse_resume_file(path)
            if not text.strip():
                self.status_label.configure(text="Dateiinhalt ist leer", text_color=CLR_DANGER)
                return

            self.resume_text = text

            self.preview.configure(state="normal")
            self.preview.delete("1.0", "end")
            preview_text = text[:2000]
            if len(text) > 2000:
                preview_text += "\n\n... (Inhalt gekuerzt)"
            self.preview.insert("1.0", preview_text)
            self.preview.configure(state="disabled")

            self.status_label.configure(
                text=f"Erfolgreich analysiert ({len(text)} Zeichen)", text_color=CLR_SUCCESS,
            )
            self.confirm_btn.configure(state="normal")

        except Exception as e:
            self.status_label.configure(text=f"Analyse fehlgeschlagen: {e}", text_color=CLR_DANGER)

    def _confirm(self):
        if self.use_llm_var.get():
            model_name = self.model_var.get()
            if model_name and model_name != "(Keine Modelle verfuegbar)":
                self.selected_model = model_name
        self.destroy()

    def _cancel(self):
        self.resume_text = None
        self.file_path = None
        self.selected_model = None
        self.destroy()
