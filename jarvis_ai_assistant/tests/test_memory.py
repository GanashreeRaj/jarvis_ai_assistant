"""Tests for app.memory: MemoryManager save/search/clear behaviour."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from app.database import Database
from app.memory import MemoryManager, SaveResult, tokenize, to_second_person


@pytest.fixture()
def manager(tmp_path):
    return MemoryManager(Database(tmp_path / "mem.db"))


def test_save_message(manager):
    assert manager.save_message("user", "Hello Jarvis") is True
    history = manager.get_recent_messages(10)
    assert history == [{"role": "user", "content": "Hello Jarvis"}]


def test_save_message_ignores_empty(manager):
    assert manager.save_message("user", "   ") is False
    assert manager.get_recent_messages(10) == []


def test_get_recent_messages_limit(manager):
    for i in range(5):
        manager.save_message("user", f"msg {i}")
    assert len(manager.get_recent_messages(2)) == 2


def test_clear_messages(manager):
    manager.save_message("user", "hi")
    assert manager.clear_messages() is True
    assert manager.get_recent_messages(10) == []


def test_save_memory_success(manager):
    result = manager.save_memory("I prefer Python")
    assert result == SaveResult.SAVED
    memories = manager.get_recent_memories()
    assert len(memories) == 1
    assert memories[0].content == "I prefer Python"


def test_save_memory_duplicate(manager):
    manager.save_memory("I prefer Python")
    result = manager.save_memory("I prefer Python")
    assert result == SaveResult.DUPLICATE


def test_save_memory_rejects_empty(manager):
    assert manager.save_memory("   ") == SaveResult.REJECTED


def test_save_memory_rejects_secrets(manager):
    assert manager.save_memory("my groq api key is gsk_abcdefghijklmnop") == SaveResult.REJECTED
    assert manager.get_recent_memories() == []


def test_search_memory_finds_relevant(manager):
    manager.save_memory("I prefer Python over Java")
    manager.save_memory("My favorite color is blue")
    results = manager.search_memory("python")
    assert len(results) == 1
    assert "Python" in results[0].content


def test_search_memory_no_match_returns_empty(manager):
    manager.save_memory("I prefer Python")
    assert manager.search_memory("astronomy") == []


def test_search_memory_empty_query_returns_recent(manager):
    manager.save_memory("first")
    manager.save_memory("second")
    results = manager.search_memory("")
    assert len(results) == 2


def test_clear_memory(manager):
    manager.save_memory("I prefer Python")
    assert manager.clear_memory() is True
    assert manager.get_recent_memories() == []


def test_relevant_memories_uses_personal_hint(manager):
    manager.save_memory("I prefer Python")
    results = manager.relevant_memories("what should I code in today")
    assert len(results) >= 1


def test_tokenize_removes_stopwords():
    tokens = tokenize("What do you remember about me")
    assert "remember" not in tokens
    assert "what" not in tokens


def test_to_second_person():
    assert to_second_person("I prefer Python") == "you prefer Python"
