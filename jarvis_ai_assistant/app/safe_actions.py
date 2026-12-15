"""Allowlisted actions JARVIS may perform on the computer.

SECURITY MODEL: nothing in this file ever runs text produced by the LLM.
Every action is a fixed Python function registered in ``SAFE_ACTIONS``.
Arguments are validated against allowlists (site names, app names) or strict
patterns (domain names) before use, and no shell is ever invoked.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import platform
import re
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote_plus

logger = logging.getLogger(__name__)

IS_WINDOWS = os.name == "nt"


@dataclass(frozen=True)
class ActionResult:
    """Outcome of a safe action."""

    success: bool
    message: str
    exit_requested: bool = False
    stop_speech: bool = False


@dataclass(frozen=True)
class SafeAction:
    """A registered, allowlisted action."""

    name: str
    description: str
    handler: Callable[[str], ActionResult]
    needs_argument: bool = False


# --- Allowlists -----------------------------------------------------------
# key -> (spoken label, url).  ADD NEW FAVOURITE SITES HERE.
KNOWN_SITES: dict[str, tuple[str, str]] = {
    "google": ("Google", "https://www.google.com"),
    "youtube": ("YouTube", "https://www.youtube.com"),
    "github": ("GitHub", "https://github.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "google maps": ("Google Maps", "https://maps.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "google calendar": ("Google Calendar", "https://calendar.google.com"),
    "stack overflow": ("Stack Overflow", "https://stackoverflow.com"),
    "wikipedia": ("Wikipedia", "https://www.wikipedia.org"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
}
SITE_ALIASES = {
    "you tube": "youtube", "git hub": "github", "g mail": "gmail", "google mail": "gmail",
    "email": "gmail", "maps": "google maps", "drive": "google drive",
    "calendar": "google calendar", "stackoverflow": "stack overflow", "stack over flow": "stack overflow",
}

# key -> (spoken label, executable).  ONLY these programs can ever be launched.
APP_ALLOWLIST: dict[str, tuple[str, str]] = {
    "notepad": ("Notepad", "notepad.exe"),
    "calculator": ("Calculator", "calc.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "file explorer": ("File Explorer", "explorer.exe"),
    "snipping tool": ("Snipping Tool", "snippingtool.exe"),
}
APP_ALIASES = {
    "calc": "calculator", "mspaint": "paint", "explorer": "file explorer", "files": "file explorer",
    "windows explorer": "file explorer", "note pad": "notepad", "snip tool": "snipping tool",
}

_DOMAIN_RE = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_BLOCKED_SUFFIXES = (
    ".exe", ".bat", ".cmd", ".msi", ".ps1", ".vbs", ".scr", ".dll", ".zip",
    ".local", ".internal", ".localhost", ".lan", ".onion",
)


def resolve_site(name: str) -> Optional[str]:
    """Map a spoken site name to a KNOWN_SITES key, or None."""
    key = re.sub(r"\s+", " ", name.strip().lower())
    key = SITE_ALIASES.get(key, key)
    return key if key in KNOWN_SITES else None


def resolve_app(name: str) -> Optional[str]:
    """Map a spoken app name to an APP_ALLOWLIST key, or None."""
    key = re.sub(r"\s+", " ", name.strip().lower())
    key = APP_ALIASES.get(key, key)
    return key if key in APP_ALLOWLIST else None


def normalize_website(text: str) -> Optional[str]:
    """Return a safe ``https://host`` URL for a plain domain name, else None.

    Accepts things like ``github.com``, ``https://example.org/page`` or the
    spoken ``github dot com``. Rejects IP addresses, localhost, credentials,
    ports, non-http schemes and executable-looking suffixes. Paths are dropped.
    """
    value = re.sub(r"\s+dot\s+", ".", text.strip().lower())
    if not value or re.search(r"\s", value):
        return None
    if "://" in value:
        scheme, _, value = value.partition("://")
        if scheme not in ("http", "https"):
            return None
    elif ":" in value.split("/", 1)[0]:
        return None  # javascript:, file:, host:port ...
    host = re.split(r"[/?#]", value, maxsplit=1)[0]
    if "@" in host or ":" in host or not _DOMAIN_RE.match(host):
        return None
    if host.endswith(_BLOCKED_SUFFIXES):
        return None
    return f"https://{host}"


# --- Low-level effectors (module level so tests can replace them) ----------
def open_url(url: str) -> bool:
    """Open a URL in the default browser."""
    return bool(webbrowser.open(url, new=2))


def launch_process(executable: str) -> None:
    """Start an allowlisted executable (list form, no shell)."""
    subprocess.Popen([executable], shell=False)  # noqa: S603


# --- Handlers ---------------------------------------------------------------
def _open_site(argument: str) -> ActionResult:
    key = resolve_site(argument)
    if key is None:
        return ActionResult(False, "That site is not on my approved list.")
    label, url = KNOWN_SITES[key]
    if open_url(url):
        return ActionResult(True, f"Opening {label}.")
    return ActionResult(False, f"I couldn't open {label} in your browser.")


def _open_website(argument: str) -> ActionResult:
    url = normalize_website(argument)
    if url is None:
        return ActionResult(False, "That doesn't look like a valid, safe website address.")
    if open_url(url):
        return ActionResult(True, f"Opening {url.removeprefix('https://')}.")
    return ActionResult(False, "I couldn't open your browser.")


def _search_google(argument: str) -> ActionResult:
    query = re.sub(r"\s+", " ", argument).strip()[:200]
    if not query:
        return ActionResult(False, "What would you like me to search for?")
    if open_url(f"https://www.google.com/search?q={quote_plus(query)}"):
        return ActionResult(True, f"Searching Google for {query}.")
    return ActionResult(False, "I couldn't open your browser.")


def _open_app(argument: str) -> ActionResult:
    key = resolve_app(argument)
    if key is None:
        return ActionResult(False, "That application is not on my approved list.")
    label, executable = APP_ALLOWLIST[key]
    if not IS_WINDOWS:
        return ActionResult(False, "Launching applications is only supported on Windows.")
    try:
        launch_process(executable)
    except OSError:
        logger.exception("Failed to launch %s", executable)
        return ActionResult(False, f"I couldn't start {label}.")
    return ActionResult(True, f"Opening {label}.")


def _time_text(now: dt.datetime) -> str:
    return now.strftime("%I:%M %p").lstrip("0")


def _date_text(now: dt.datetime) -> str:
    return f"{now.strftime('%A')}, {now.day} {now.strftime('%B %Y')}"


def _get_time(_: str) -> ActionResult:
    return ActionResult(True, f"It's {_time_text(dt.datetime.now())}.")


def _get_date(_: str) -> ActionResult:
    return ActionResult(True, f"Today is {_date_text(dt.datetime.now())}.")


def _get_datetime(_: str) -> ActionResult:
    now = dt.datetime.now()
    return ActionResult(True, f"It's {_time_text(now)} on {_date_text(now)}.")


def _system_info(_: str) -> ActionResult:
    parts = [f"{platform.system()} {platform.release()} on {platform.machine() or 'unknown hardware'}"]
    parts.append(f"{os.cpu_count() or '?'} logical processors")
    try:
        import psutil

        parts.append(f"CPU load {psutil.cpu_percent(interval=0.3):.0f} percent")
        mem = psutil.virtual_memory()
        parts.append(f"memory {mem.percent:.0f} percent of {mem.total / 1024 ** 3:.1f} gigabytes in use")
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if battery is not None:
            parts.append(f"battery at {battery.percent:.0f} percent")
    except Exception:  # psutil missing or unsupported - fall back gracefully
        pass
    try:
        root = os.path.abspath(os.sep)
        usage = shutil.disk_usage(root)
        parts.append(f"{usage.free / 1024 ** 3:.0f} gigabytes free on the system drive")
    except OSError:
        pass
    return ActionResult(True, "System report: " + ", ".join(parts) + ".")


def _capabilities(_: str) -> ActionResult:
    sites = ", ".join(v[0] for v in list(KNOWN_SITES.values())[:6])
    apps = ", ".join(v[0] for v in APP_ALLOWLIST.values())
    return ActionResult(
        True,
        "Here is what I can do. I can chat and answer questions, and remember things you ask me "
        "to remember. I can open approved sites such as " + sites + ", or any website address you "
        "name, and search Google. I can tell you the time and date, show system information, and "
        "open " + apps + ". I cannot run arbitrary commands or change your files.",
    )


def _stop_speaking(_: str) -> ActionResult:
    return ActionResult(True, "Stopping.", stop_speech=True)


def _exit_app(_: str) -> ActionResult:
    return ActionResult(True, "Goodbye. Shutting down.", exit_requested=True)


SAFE_ACTIONS: dict[str, SafeAction] = {
    a.name: a
    for a in (
        SafeAction("open_site", "Open an approved website by name", _open_site, True),
        SafeAction("open_website", "Open a validated website address", _open_website, True),
        SafeAction("search_google", "Search Google", _search_google, True),
        SafeAction("open_app", "Open an allowlisted Windows application", _open_app, True),
        SafeAction("get_time", "Tell the current time", _get_time),
        SafeAction("get_date", "Tell today's date", _get_date),
        SafeAction("get_datetime", "Tell the current date and time", _get_datetime),
        SafeAction("system_info", "Show system information", _system_info),
        SafeAction("capabilities", "Explain what JARVIS can do", _capabilities),
        SafeAction("stop_speaking", "Stop talking", _stop_speaking),
        SafeAction("exit_app", "Close JARVIS", _exit_app),
    )
}
