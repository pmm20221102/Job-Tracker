"""JobTracker's bridge to ego lite's local browser CLI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlsplit
from uuid import uuid4


_RESULT_PREFIX = "JOBTRACKER_RESULT "
_PROFILE = "JobTracker"
_LOGIN_URL = "https://www.linkedin.com/login"
_PROFILE_SETUP = """
const matching = (await profiles()).filter(({name}) => name === "JobTracker");
if (matching.length !== 1) {
    console.log("JOBTRACKER_RESULT " + JSON.stringify({
        code: matching.length ? "DUPLICATE_PROFILE" : "MISSING_PROFILE"
    }));
} else {
    const profileId = matching[0].id;
"""
_PAGE_STATE = r"""
() => {
    const hostname = location.hostname;
    if (location.protocol !== "https:" || (hostname !== "linkedin.com" && !hostname.endsWith(".linkedin.com"))) {
        return "UNEXPECTED_PAGE";
    }
    if (/^\/(?:login|uas|authwall|checkpoint|challenge|signup)(?:\/|$)/i.test(location.pathname)
        || document.querySelector('a.nav__button-secondary[href*="/login"], .authwall-join-form')
        || Array.from(document.querySelectorAll('input[type="password"]')).some(input => input.getClientRects().length)) {
        return "LOGIN_REQUIRED";
    }
    if (performance.getEntriesByType("navigation")[0]?.responseStatus >= 400) {
        return "UNEXPECTED_PAGE";
    }
    return "OK";
}
"""


class EgoBrowserError(RuntimeError):
    """The local browser or selected page is unavailable."""


class LinkedInLoginRequired(EgoBrowserError):
    """LinkedIn needs the user to sign in or complete verification."""


def is_linkedin_url(url: str) -> bool:
    parts = urlsplit(url)
    hostname = parts.hostname or ""
    return (
        parts.scheme == "https"
        and not parts.username
        and not parts.password
        and (hostname == "linkedin.com" or hostname.endswith(".linkedin.com"))
    )


def _find_executable() -> str:
    installed = shutil.which("ego-browser")
    if installed:
        return installed

    if os.name == "nt":
        local = (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "ego" / "active_version_dir" / "ego-browser.exe"
        )
        home_install = (
            Path.home() / ".local" / "share" / "ego" / "active_version_dir" / "ego-browser.exe"
        )
        for candidate in (local, home_install):
            if candidate.is_file():
                return str(candidate)
        for variable in ("ProgramW6432", "ProgramFiles"):
            if root := os.environ.get(variable):
                app = Path(root) / "Citro Labs" / "ego lite" / "Application"
                versions = (
                    candidate for candidate in app.glob("*/ego-browser.exe")
                    if all(part.isdecimal() for part in candidate.parent.name.split("."))
                )
                newest = max(
                    versions,
                    key=lambda candidate: tuple(map(int, candidate.parent.name.split("."))),
                    default=None,
                )
                if newest:
                    return str(newest)
    raise EgoBrowserError("ego-browser wurde nicht gefunden. Bitte ego lite installieren.")


class EgoBrowser:
    """Use a dedicated Profile for searches, description retrieval and manual login."""

    def __init__(self, executable: str | None = None):
        self._executable = executable

    def _run(self, script: str, *, timeout: int = 45):
        executable = self._executable or _find_executable()
        try:
            result = subprocess.run(
                [executable, "nodejs"],
                input=_PROFILE_SETUP + script + "\n}\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise EgoBrowserError("Zeitüberschreitung beim Aufruf von ego lite.") from exc
        except OSError as exc:
            raise EgoBrowserError("ego-browser konnte nicht gestartet werden.") from exc

        output = result.stdout + "\n" + result.stderr
        payload = next((
            line.removeprefix(_RESULT_PREFIX) for line in reversed(output.splitlines())
            if line.startswith(_RESULT_PREFIX)
        ), None)
        if result.returncode or payload is None:
            if "bootstrap" in output.lower():
                raise EgoBrowserError("Bitte ego lite öffnen und den Vorgang wiederholen.")
            raise EgoBrowserError("ego lite konnte die Browseraktion nicht abschließen.")

        try:
            response = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise EgoBrowserError("Ungültige Antwort von ego-browser.") from exc
        if not isinstance(response, dict):
            raise EgoBrowserError("Ungültige Antwort von ego-browser.")
        code = response.get("code")
        if code == "MISSING_PROFILE":
            raise EgoBrowserError(f'Bitte in ego lite ein Browserprofil „{_PROFILE}“ anlegen.')
        if code == "DUPLICATE_PROFILE":
            raise EgoBrowserError(f'Bitte in ego lite genau ein Profil „{_PROFILE}“ verwenden.')
        if code == "LOGIN_REQUIRED":
            raise LinkedInLoginRequired("LinkedIn: Bitte über „Anmelden / Konto wechseln“ anmelden oder die Verifizierung abschließen.")
        if code == "UNEXPECTED_PAGE":
            raise EgoBrowserError("LinkedIn hat die angeforderte Seite nicht angezeigt.")
        if code == "WORKFLOW_ERROR":
            raise EgoBrowserError(response.get("message") or "LinkedIn-Browseraktion fehlgeschlagen.")
        if "value" not in response:
            raise EgoBrowserError("Ungültige Antwort von ego-browser.")
        return response["value"]

    def open_linkedin_login(self):
        # A visible, user-controlled tab is needed for account choice, passwords and MFA.
        self._run(f"""
const task = await taskSpace("JobTracker LinkedIn sign-in {uuid4().hex[:8]}", {{profileId}});
try {{
    await task.page("p1").goto({json.dumps(_LOGIN_URL)}, {{waitUntil: "domcontentloaded", timeout: 15000}});
}} catch (error) {{
    await task.finish({{keep: []}});
    throw error;
}}
await task.handOff();
console.log("JOBTRACKER_RESULT " + JSON.stringify({{value: true}}));
""")

    def run_linkedin_task(self, workflow: str, inputs: dict, *, timeout: int):
        """Run an application-owned workflow in one dedicated LinkedIn tab."""
        return self._run(f"""
const state = {_PAGE_STATE};
const task = await taskSpace("JobTracker LinkedIn search {uuid4().hex[:8]}", {{profileId}});
const page = task.page("p1");
let result;
try {{
    const run = {workflow};
    result = {{value: await run(page, {json.dumps(inputs)})}};
}} catch (error) {{
    const code = await page.evaluate(state).catch(() => "OK");
    result = code === "LOGIN_REQUIRED" ? {{code}} : {{
        code: "WORKFLOW_ERROR",
        message: String(error.message || error).split("\\n")[0]
    }};
}} finally {{
    await task.finish({{keep: []}});
}}
console.log("JOBTRACKER_RESULT " + JSON.stringify(result));
""", timeout=timeout)

    def inspect(self, url: str, expression: str, *, selector: str | None = None):
        if not is_linkedin_url(url):
            raise EgoBrowserError("Das JobTracker-Browserprofil ist für LinkedIn reserviert.")
        return self._run(f"""
const state = {_PAGE_STATE};
const task = await taskSpace("JobTracker LinkedIn {uuid4().hex[:8]}", {{profileId}});
let result;
try {{
    const page = task.page("p1");
    await page.goto({json.dumps(url)}, {{waitUntil: "domcontentloaded", timeout: 20000}});
    const selector = {json.dumps(selector)};
    if (selector && await page.evaluate(state) === "OK") {{
        try {{
            await page.waitForSelector(selector, {{state: "attached", timeout: 6000}});
        }} catch (error) {{
            // A valid page can be empty, or it can have redirected to sign-in.
            if (await page.evaluate(state) !== "OK") {{
                throw error;
            }}
        }}
    }}
    const code = await page.evaluate(state);
    result = code === "OK"
        ? {{value: await page.evaluate({json.dumps(expression)})}}
        : {{code}};
}} finally {{
    await task.finish({{keep: []}});
}}
console.log("JOBTRACKER_RESULT " + JSON.stringify(result));
""")
