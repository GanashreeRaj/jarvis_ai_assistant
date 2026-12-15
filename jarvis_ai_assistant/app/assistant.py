"""Orchestrator that ties memory, the command router and the LLM together.

Contains no GUI or audio code, so it is easy to unit test and easy to reuse
(e.g. from a future CLI). The GUI drives this class from background threads
and receives results through plain Python return values / callbacks.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.command_router import Command, CommandRouter, CommandType
from app.config import AppSettings
from app.llm_service import LLMError, LLMService
from app.memory import MemoryManager, SaveResult
from app.utils import redact_secrets

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AssistantReply:
    """Result of handling one user utterance."""

    text: str
    command: Command
    exit_requested: bool = False
    stop_speech: bool = False
    is_error: bool = False


class Assistant:
    """Routes a user message to memory operations, safe actions, or the LLM."""

    def __init__(
        self,
        memory: MemoryManager,
        router: CommandRouter,
        llm: LLMService,
        get_settings,
    ) -> None:
        self.memory = memory
        self.router = router
        self.llm = llm
        self._get_settings: callable = get_settings

    def handle(self, user_text: str) -> AssistantReply:
        """Classify and handle one utterance. Never raises."""
        user_text = redact_secrets(user_text.strip())
        if not user_text:
            return AssistantReply("I didn't catch that.", Command(CommandType.CHAT, raw=user_text))

        self.memory.save_message("user", user_text)
        command = self.router.classify(user_text)
        try:
            reply = self._dispatch(user_text, command)
        except Exception:
            logger.exception("Unhandled error while producing a reply")
            reply = AssistantReply(
                "Something went wrong on my end handling that. Let's try again.",
                command, is_error=True)
        if reply.text:
            self.memory.save_message("assistant", reply.text)
        return reply

    def _dispatch(self, user_text: str, command: Command) -> AssistantReply:
        if command.type is CommandType.MEMORY_SAVE:
            result = self.memory.save_memory(command.argument)
            text = {
                SaveResult.SAVED: "Got it, I'll remember that.",
                SaveResult.DUPLICATE: "I already have that noted.",
                SaveResult.REJECTED: "I won't store that — it looks like sensitive information "
                                      "such as a password or key.",
                SaveResult.ERROR: "I couldn't save that to memory right now.",
            }[result]
            return AssistantReply(text, command, is_error=result == SaveResult.ERROR)

        if command.type is CommandType.MEMORY_FORGET:
            ok = self.memory.clear_memory()
            text = "I've cleared everything I remembered about you." if ok else \
                "I couldn't clear memory right now."
            return AssistantReply(text, command, is_error=not ok)

        if command.type is CommandType.MEMORY_RECALL:
            query = command.argument or user_text
            records = (self.memory.search_memory(query) if command.argument
                       else self.memory.get_recent_memories(8))
            if not records:
                text = "I don't have anything stored about that yet." if command.argument \
                    else "I don't have anything stored in memory yet."
            else:
                items = "; ".join(r.content for r in records)
                text = f"Here's what I remember: {items}."
            return AssistantReply(text, command)

        if command.type is CommandType.SAFE_ACTION:
            result = self.router.execute(command)
            return AssistantReply(
                result.message, command,
                exit_requested=result.exit_requested, stop_speech=result.stop_speech,
                is_error=not result.success,
            )

        if command.type is CommandType.UNSUPPORTED:
            return AssistantReply(self.router.unsupported_reply(command), command, is_error=True)

        return self._chat(user_text, command)

    def _chat(self, user_text: str, command: Command) -> AssistantReply:
        settings: AppSettings = self._get_settings()
        history = self.memory.get_recent_messages(settings.history_size)
        if history and history[-1]["role"] == "user":
            history = history[:-1]  # drop the message we're about to send, avoid duplication
        memories = self.memory.relevant_memories(user_text)
        try:
            text = self.llm.reply(user_text, history, memories)
        except LLMError as exc:
            logger.warning("LLM error [%s]: %s", exc.status, exc.user_message)
            return AssistantReply(exc.user_message, command, is_error=True)
        return AssistantReply(text, command)
