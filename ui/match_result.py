"""Match result display panel - shows scoring results with progress bars."""
import json
import customtkinter as ctk
from ui.theme import (
    CLR_CARD, CLR_CARD_ALT, CLR_SURFACE,
    CLR_PRIMARY, CLR_SUCCESS, CLR_WARNING, CLR_DANGER,
    CLR_TEXT, CLR_TEXT_SEC, CLR_TEXT_MUTED,
    FONT_HEADING, FONT_BODY, FONT_SMALL, FONT_CAPTION,
    PAD_XS, PAD_SM, PAD_MD, PAD_LG,
    RADIUS_MD, RADIUS_LG, RADIUS_XL,
)


class MatchResultPanel(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color="transparent")

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=PAD_LG, pady=PAD_LG)

        self._show_empty()

    def _show_empty(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self.scroll, text="Bitte laden Sie zuerst einen Lebenslauf hoch",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_MUTED,
        ).pack(pady=60)

    def display_result(self, result: dict):
        for w in self.scroll.winfo_children():
            w.destroy()

        # -- Composite Score --
        composite = result["composite_score"]
        grade = result["grade"]

        score_frame = ctk.CTkFrame(
            self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_XL,
        )
        score_frame.pack(fill="x", pady=(0, PAD_LG))

        if composite >= 80:
            color = CLR_SUCCESS
        elif composite >= 60:
            color = CLR_PRIMARY
        elif composite >= 40:
            color = CLR_WARNING
        else:
            color = CLR_DANGER

        ctk.CTkLabel(
            score_frame, text="Gesamtpassung",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY),
            text_color=CLR_TEXT_MUTED,
        ).pack(pady=(PAD_LG, PAD_XS))
        ctk.CTkLabel(
            score_frame, text=f"{composite}",
            font=ctk.CTkFont(family="Segoe UI", size=48, weight="bold"),
            text_color=color,
        ).pack()
        ctk.CTkLabel(
            score_frame, text=grade,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=color,
        ).pack(pady=(PAD_XS, PAD_LG))

        # -- LLM indicator --
        if result.get("llm_enhanced"):
            ctk.CTkLabel(
                self.scroll, text="LLM-Tiefenanalyse verwendet",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
                text_color="#A78BFA",
            ).pack(anchor="w", pady=(0, PAD_MD))

        # -- Overall Confidence --
        confidence = result.get("overall_confidence", "")
        if confidence:
            conf_colors = {"high": CLR_SUCCESS, "medium": CLR_WARNING, "low": CLR_DANGER}
            conf_labels = {"high": "Hoch", "medium": "Mittel", "low": "Niedrig"}
            conf_frame = ctk.CTkFrame(
                self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
            )
            conf_frame.pack(fill="x", pady=(0, PAD_MD))
            ctk.CTkLabel(
                conf_frame, text="Bewertungssicherheit",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_MD, PAD_XS))
            ctk.CTkLabel(
                conf_frame, text=conf_labels.get(confidence, confidence),
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL, weight="bold"),
                text_color=conf_colors.get(confidence, CLR_TEXT_MUTED),
            ).pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))

        # -- Must-have Missing --
        must_have_missing = result.get("must_have_missing", [])
        if must_have_missing:
            missing_frame = ctk.CTkFrame(
                self.scroll, fg_color="#7F1D1D", corner_radius=RADIUS_LG,
            )
            missing_frame.pack(fill="x", pady=(0, PAD_MD))
            ctk.CTkLabel(
                missing_frame, text="Fehlende Kernanforderungen",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
                text_color=CLR_DANGER,
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_MD, PAD_XS))
            for item in must_have_missing:
                ctk.CTkLabel(
                    missing_frame, text=f"• {item}",
                    font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                    text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                ).pack(anchor="w", padx=PAD_LG, pady=2)
            ctk.CTkFrame(missing_frame, height=1, fg_color=CLR_DANGER).pack(
                fill="x", padx=PAD_LG, pady=(PAD_SM, 0))
            ctk.CTkLabel(
                missing_frame, text="Diese Anforderungen sind kritisch und können im Bewerbungsgespräch hinterfragt werden.",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
                text_color=CLR_DANGER,
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_MD))

        # -- Overall reason --
        if result.get("overall_reason"):
            reason_frame = ctk.CTkFrame(
                self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
            )
            reason_frame.pack(fill="x", pady=(0, PAD_MD))
            ctk.CTkLabel(
                reason_frame, text="Zusammenfassung",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_MD, PAD_XS))
            ctk.CTkLabel(
                reason_frame, text=result["overall_reason"],
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
            ).pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))

        # -- Dimension Scores --
        dims = result["dimensions"]
        dim_config = [
            ("tech", "Technische Faehigkeiten", CLR_PRIMARY),
            ("experience", "Berufserfahrung", CLR_SUCCESS),
            ("education", "Bildung", "#A78BFA"),
            ("location", "Standort", "#F97316"),
            ("salary", "Gehalt", "#14B8A6"),
        ]

        for key, label, color in dim_config:
            if key not in dims:
                continue
            dim = dims[key]
            self._add_dimension(self.scroll, label, dim["score"], dim["reason"], color)

        # -- Skills Analysis (Detailed) --
        requirements_analysis = result.get("requirements_analysis", [])

        if requirements_analysis:
            skills_frame = ctk.CTkFrame(
                self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
            )
            skills_frame.pack(fill="x", pady=(PAD_MD, 0))

            # Header with summary
            strong_count = sum(1 for r in requirements_analysis if r.get("match_level") == "strong")
            partial_count = sum(1 for r in requirements_analysis if r.get("match_level") == "partial")
            weak_count = sum(1 for r in requirements_analysis if r.get("match_level") == "weak")
            missing_count = sum(1 for r in requirements_analysis if r.get("match_level") == "missing")

            summary_text = f"Faehigkeitsanalyse ({len(requirements_analysis)} Anforderungen)"
            summary_text += f" | Strong: {strong_count} | Partial: {partial_count}"
            summary_text += f" | Weak: {weak_count} | Missing: {missing_count}"

            ctk.CTkLabel(
                skills_frame, text=summary_text,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_LG, PAD_SM))

            # Each requirement
            for req in requirements_analysis:
                self._add_requirement_row(skills_frame, req)

        else:
            # Fallback to simple display if no requirements_analysis
            matched = result.get("matched_skills", [])
            missing = result.get("missing_skills", [])

            if matched or missing:
                skills_frame = ctk.CTkFrame(
                    self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
                )
                skills_frame.pack(fill="x", pady=(PAD_MD, 0))

                ctk.CTkLabel(
                    skills_frame, text="Faehigkeitsanalyse",
                    font=ctk.CTkFont(family="Segoe UI", size=FONT_HEADING, weight="bold"),
                ).pack(anchor="w", padx=PAD_LG, pady=(PAD_LG, PAD_SM))

                if matched:
                    ctk.CTkLabel(
                        skills_frame, text="Uebereinstimmende Faehigkeiten:",
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_SUCCESS,
                    ).pack(anchor="w", padx=PAD_LG)
                    ctk.CTkLabel(
                        skills_frame, text=", ".join(matched),
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                    ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_SM))

                if missing:
                    ctk.CTkLabel(
                        skills_frame, text="Fehlende Faehigkeiten:",
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_DANGER,
                    ).pack(anchor="w", padx=PAD_LG)
                    ctk.CTkLabel(
                        skills_frame, text=", ".join(missing),
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                    ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_SM))

                strengths = result.get("strengths", [])
                if strengths:
                    ctk.CTkLabel(
                        skills_frame, text="Staerken:",
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_SUCCESS,
                    ).pack(anchor="w", padx=PAD_LG)
                    ctk.CTkLabel(
                        skills_frame, text=", ".join(strengths),
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                    ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_SM))

                weaknesses = result.get("weaknesses", [])
                if weaknesses:
                    ctk.CTkLabel(
                        skills_frame, text="Schwaechen:",
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color="#F97316",
                    ).pack(anchor="w", padx=PAD_LG)
                    ctk.CTkLabel(
                        skills_frame, text=", ".join(weaknesses),
                        font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                        text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                    ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_LG))

        # -- Risk Points --
        overall_risk = result.get("overall_risk", [])
        if overall_risk:
            risk_frame = ctk.CTkFrame(
                self.scroll, fg_color=CLR_CARD, corner_radius=RADIUS_LG,
            )
            risk_frame.pack(fill="x", pady=(PAD_MD, 0))
            ctk.CTkLabel(
                risk_frame, text="Risikopunkte (Interview)",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
                text_color=CLR_WARNING,
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_MD, PAD_XS))
            for risk in overall_risk:
                ctk.CTkLabel(
                    risk_frame, text=f"• {risk}",
                    font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                    text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
                ).pack(anchor="w", padx=PAD_LG, pady=2)
            ctk.CTkFrame(risk_frame, height=1, fg_color=CLR_WARNING).pack(
                fill="x", padx=PAD_LG, pady=(PAD_SM, 0))
            ctk.CTkLabel(
                risk_frame, text="Bereiten Sie sich auf diese Fragen im Bewerbungsgespräch vor.",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
                text_color=CLR_WARNING,
            ).pack(anchor="w", padx=PAD_LG, pady=(PAD_XS, PAD_MD))

    def _add_requirement_row(self, parent, req: dict):
        """Add a single requirement analysis row."""
        # Match level colors
        level_colors = {
            "strong": CLR_SUCCESS,
            "partial": CLR_PRIMARY,
            "weak": "#F97316",
            "missing": CLR_DANGER,
        }
        level_labels = {
            "strong": "Strong",
            "partial": "Partial",
            "weak": "Weak",
            "missing": "Missing",
        }

        match_level = req.get("match_level", "missing")
        level_color = level_colors.get(match_level, CLR_TEXT_MUTED)
        level_label = level_labels.get(match_level, match_level)

        importance = req.get("importance", "implicit")
        importance_colors = {
            "must-have": CLR_DANGER,
            "nice-to-have": CLR_WARNING,
            "implicit": CLR_TEXT_MUTED,
        }
        importance_color = importance_colors.get(importance, CLR_TEXT_MUTED)

        # Requirement row
        row = ctk.CTkFrame(parent, fg_color=CLR_CARD_ALT, corner_radius=RADIUS_MD)
        row.pack(fill="x", padx=PAD_LG, pady=PAD_XS)

        # Header: requirement + match level + importance
        header = ctk.CTkFrame(row, fg_color="transparent")
        header.pack(fill="x", padx=PAD_MD, pady=(PAD_SM, 0))

        # Match level badge
        ctk.CTkLabel(
            header, text=f"[{level_label}]",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL, weight="bold"),
            text_color=level_color,
        ).pack(side="left")

        # Importance badge
        ctk.CTkLabel(
            header, text=f"({importance})",
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=importance_color,
        ).pack(side="left", padx=PAD_XS)

        # Requirement text
        requirement_text = req.get("requirement", "")
        ctk.CTkLabel(
            header, text=requirement_text,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
            text_color=CLR_TEXT, wraplength=500, justify="left",
        ).pack(side="left", padx=PAD_XS)

        # Evidence
        evidence = req.get("evidence", "")
        if evidence:
            evidence_frame = ctk.CTkFrame(row, fg_color="transparent")
            evidence_frame.pack(fill="x", padx=PAD_MD, pady=(0, PAD_XS))

            ctk.CTkLabel(
                evidence_frame, text="Evidenz:",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
                text_color=CLR_TEXT_MUTED,
            ).pack(anchor="w")

            ctk.CTkLabel(
                evidence_frame, text=evidence,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
            ).pack(anchor="w", padx=(PAD_MD, 0))

        # Gap (if not strong)
        gap = req.get("gap", "")
        if gap and match_level != "strong":
            gap_frame = ctk.CTkFrame(row, fg_color="transparent")
            gap_frame.pack(fill="x", padx=PAD_MD, pady=(0, PAD_SM))

            ctk.CTkLabel(
                gap_frame, text="Gap:",
                font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
                text_color=CLR_WARNING,
            ).pack(anchor="w")

            ctk.CTkLabel(
                gap_frame, text=gap,
                font=ctk.CTkFont(family="Segoe UI", size=FONT_SMALL),
                text_color=CLR_TEXT_SEC, wraplength=500, justify="left",
            ).pack(anchor="w", padx=(PAD_MD, 0))

    def _add_dimension(self, parent, label: str, score: int, reason: str, color: str):
        frame = ctk.CTkFrame(parent, fg_color=CLR_CARD_ALT, corner_radius=RADIUS_LG)
        frame.pack(fill="x", pady=PAD_XS)

        # Header row
        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.pack(fill="x", padx=PAD_LG, pady=(PAD_MD, PAD_XS))

        ctk.CTkLabel(
            header, text=label,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_BODY, weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            header, text=f"{score}",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=color,
        ).pack(side="right")

        # Progress bar
        bar = ctk.CTkProgressBar(frame, progress_color=color, height=8, corner_radius=4)
        bar.pack(fill="x", padx=PAD_LG, pady=(0, PAD_XS))
        bar.set(score / 100.0)

        # Reason
        ctk.CTkLabel(
            frame, text=reason,
            font=ctk.CTkFont(family="Segoe UI", size=FONT_CAPTION),
            text_color=CLR_TEXT_MUTED, wraplength=500, justify="left",
        ).pack(anchor="w", padx=PAD_LG, pady=(0, PAD_MD))
