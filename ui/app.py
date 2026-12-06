"""Main application window."""
import customtkinter as ctk
from ui.sidebar import Sidebar
from ui.job_list import JobListView
from ui.linkedin_search import LinkedInSearchView
from ui.resume_view import ResumeView
from ui.progress_dialog import run_batch_import
from ui.theme import CLR_BG


class App(ctk.CTk):
    def __init__(self, db_module):
        super().__init__()
        self.db = db_module
        self.selected_job = None

        # Window setup
        self.title("JobTracker")
        self.geometry("1160x740")
        self.minsize(900, 540)

        # Dark theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=CLR_BG)

        # Layout: sidebar + content
        self.sidebar = Sidebar(self, on_navigate=self._navigate)
        self.sidebar.pack(side="left", fill="y")

        self.content = ctk.CTkFrame(self, fg_color=CLR_BG)
        self.content.pack(side="left", fill="both", expand=True)

        # Views
        self.views = {}
        self.views["jobs"] = JobListView(self.content, self.db, on_select_job=self._on_select_job)
        self.views["linkedin_search"] = LinkedInSearchView(
            self.content, self.db, on_import_done=self._on_linkedin_import)
        self.views["resume"] = ResumeView(self.content, self.db)

        self.current_view = None

    def show_view(self, key):
        if self.current_view:
            self.views[self.current_view].pack_forget()
        self.views[key].pack(fill="both", expand=True)
        self.current_view = key

    def _navigate(self, key):
        self.show_view(key)

    def _on_select_job(self, job):
        self.selected_job = job

    def _on_linkedin_import(self, imported_jobs):
        jobs_view = self.views["jobs"]
        jobs_view._refresh()
        if imported_jobs:
            run_batch_import(
                self, self.db, imported_jobs, self.db.get_default_resume(),
                on_complete=lambda success, fail: jobs_view._refresh(),
            )

    def start(self):
        self.sidebar.set_default()
        self.mainloop()
