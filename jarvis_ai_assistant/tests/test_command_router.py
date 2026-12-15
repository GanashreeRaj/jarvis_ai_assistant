"""Tests for app.command_router: classification and safe-action execution."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from app.command_router import Command, CommandRouter, CommandType
from app import safe_actions


@pytest.fixture()
def router():
    return CommandRouter(get_name=lambda: "Jarvis")


def test_classify_chat(router):
    cmd = router.classify("Jarvis, tell me a joke")
    assert cmd.type == CommandType.CHAT


def test_classify_open_google_is_safe_action(router):
    cmd = router.classify("Jarvis, open Google")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.action == "open_site"
    assert cmd.argument == "google"


def test_classify_open_youtube_alias(router):
    cmd = router.classify("open you tube")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.argument == "youtube"


def test_classify_search_google(router):
    cmd = router.classify("search google for python tutorials")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.action == "search_google"
    assert cmd.argument == "python tutorials"


def test_classify_time(router):
    cmd = router.classify("what time is it")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.action == "get_time"


def test_classify_date(router):
    cmd = router.classify("what's the date today")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.action == "get_date"


def test_classify_system_info(router):
    cmd = router.classify("show me the system information")
    assert cmd.action == "system_info"


def test_classify_remember(router):
    cmd = router.classify("Jarvis, remember that I prefer Python")
    assert cmd.type == CommandType.MEMORY_SAVE
    assert cmd.argument == "I prefer Python"


def test_classify_recall_all(router):
    cmd = router.classify("what do you remember about me")
    assert cmd.type == CommandType.MEMORY_RECALL


def test_classify_forget(router):
    cmd = router.classify("forget everything you know about me")
    assert cmd.type == CommandType.MEMORY_FORGET


def test_classify_unsupported_open_unknown_app(router):
    cmd = router.classify("open notepad plus plus")
    assert cmd.type == CommandType.UNSUPPORTED


def test_classify_unsupported_dangerous(router):
    cmd = router.classify("delete all my files")
    assert cmd.type == CommandType.UNSUPPORTED


def test_classify_unsupported_shell(router):
    cmd = router.classify("run powershell as administrator")
    assert cmd.type == CommandType.UNSUPPORTED


def test_classify_exit(router):
    cmd = router.classify("Jarvis, exit")
    assert cmd.type == CommandType.SAFE_ACTION
    assert cmd.action == "exit_app"


def test_classify_stop(router):
    cmd = router.classify("stop talking")
    assert cmd.action == "stop_speaking"


def test_execute_allows_approved_command(router):
    cmd = Command(CommandType.SAFE_ACTION, action="get_time")
    result = router.execute(cmd)
    assert result.success is True


def test_execute_blocks_unknown_action(router):
    cmd = Command(CommandType.SAFE_ACTION, action="delete_system32")
    result = router.execute(cmd)
    assert result.success is False


def test_execute_blocks_non_safe_action_command(router):
    cmd = Command(CommandType.UNSUPPORTED)
    result = router.execute(cmd)
    assert result.success is False


def test_execute_open_site_rejects_unknown_site(router):
    cmd = Command(CommandType.SAFE_ACTION, action="open_site", argument="totally-not-a-real-site")
    result = router.execute(cmd)
    assert result.success is False


def test_execute_open_site_calls_open_url(router, monkeypatch):
    called = {}
    monkeypatch.setattr(safe_actions, "open_url", lambda url: called.setdefault("url", url) or True)
    cmd = Command(CommandType.SAFE_ACTION, action="open_site", argument="github")
    result = router.execute(cmd)
    assert result.success is True
    assert called["url"] == "https://github.com"


def test_execute_open_app_blocked_on_non_windows(router, monkeypatch):
    monkeypatch.setattr(safe_actions, "IS_WINDOWS", False)
    cmd = Command(CommandType.SAFE_ACTION, action="open_app", argument="notepad")
    result = router.execute(cmd)
    assert result.success is False


def test_execute_rejects_oversized_argument(router):
    cmd = Command(CommandType.SAFE_ACTION, action="search_google", argument="a" * 300)
    result = router.execute(cmd)
    assert result.success is False


def test_normalize_website_accepts_valid_domain():
    assert safe_actions.normalize_website("example.com") == "https://example.com"


def test_normalize_website_rejects_dangerous_scheme():
    assert safe_actions.normalize_website("javascript:alert(1)") is None


def test_normalize_website_rejects_executable_suffix():
    assert safe_actions.normalize_website("malware.exe") is None


def test_normalize_website_rejects_credentials_in_host():
    assert safe_actions.normalize_website("user:pass@example.com") is None
