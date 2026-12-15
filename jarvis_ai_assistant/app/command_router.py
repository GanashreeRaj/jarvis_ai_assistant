"""Rule-based command classification and validated execution.

The router sits between what the user says and anything that can touch the
computer. Classification is deterministic (regular expressions), never LLM
generated. Only ``SAFE_ACTION`` commands can execute, and only through
``CommandRouter.execute`` which re-validates the action against the allowlist.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from app import safe_actions
from app.safe_actions import SAFE_ACTIONS, ActionResult

logger = logging.getLogger(__name__)
_I = re.IGNORECASE


class CommandType(str, Enum):
    CHAT = "chat"
    MEMORY_SAVE = "memory_save"
    MEMORY_RECALL = "memory_recall"
    MEMORY_FORGET = "memory_forget"
    SAFE_ACTION = "safe_action"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class Command:
    """A validated, structured internal command."""

    type: CommandType
    action: str = ""
    argument: str = ""
    raw: str = ""
    reason: str = ""


_POLITE_PREFIX = re.compile(
    r"^(?:hey|hi|hello|ok|okay|please|kindly|can you|could you|would you|will you|"
    r"i want you to|i need you to|i would like you to|go ahead and)\b[\s,]*", _I)
_POLITE_SUFFIX = re.compile(r"[\s,]*\b(?:please|for me|now|thanks|thank you)$", _I)

_STOP = re.compile(r"^(?:stop|stop talking|stop speaking|be quiet|quiet|silence|shut up|enough|cancel)$", _I)
_EXIT_GOODBYE = re.compile(r"^(?:exit|quit|goodbye|good bye|bye|bye bye)$", _I)

_REMEMBER = re.compile(r"^(?:remember|memorize|keep in mind|make a note|take note)(?: that| this)?[:,]?\s+(.+)$", _I)
_RECALL_ALL = re.compile(
    r"^(?:what do you (?:remember|know)(?: about me)?|what have you (?:remembered|stored|saved|learned)(?: about me)?|"
    r"what did i (?:tell|say to) you|(?:show|list) (?:me )?(?:my |your )?memor(?:y|ies)|"
    r"tell me what you remember(?: about me)?)$", _I)
_RECALL_TOPIC = re.compile(r"^(?:what do you (?:remember|know) about|do you remember) (.+)$", _I)
_FORGET = re.compile(
    r"^(?:forget|erase|clear|delete|wipe)\b(?=.*\b(?:memory|memories|what i (?:told|said)|what you "
    r"(?:know|remember)|everything you (?:know|remember)))|^forget (?:everything|all)$", _I)

_CAPABILITIES = re.compile(
    r"^(?:what can you do|what do you do|what are (?:your|you) (?:capabilities|abilities|features|able to do)|"
    r"what are you capable of|how can you help(?: me)?|help(?: me)?|(?:show|list) (?:me )?(?:your )?"
    r"(?:commands|capabilities|features))$", _I)
_TIME = re.compile(
    r"^(?:what(?:'s|s| is)? (?:the )?(?:current )?time(?: is it)?(?: right now)?|what time is it(?: right now)?|"
    r"(?:tell|give|show) me the (?:current )?time|current time)$", _I)
_DATE = re.compile(
    r"^(?:what(?:'s|s| is)? (?:the |today'?s )?(?:current )?date(?: today)?|what day is (?:it|today)(?: today)?|"
    r"(?:tell|give|show) me (?:the |today'?s )?date|today'?s date|current date)$", _I)
_DATETIME = re.compile(r"^(?:what(?:'s|s| is)? )?(?:the )?(?:current )?(?:date and time|time and date)$", _I)
_SYSINFO = re.compile(
    r"^(?:(?:show|tell|give) me )?(?:the |my )?(?:system|computer|pc|laptop)"
    r"(?: info| information| status| stats| specs| health)$", _I)
_SEARCH = re.compile(
    r"^(?:search(?: google| the web| online)?(?: for)?|google|look up|find on google)\s+(.+)$", _I)
_OPEN = re.compile(
    r"^(open|launch|run|start|go to|navigate to|take me to|show me)\s+(?:up\s+)?(?:the\s+)?(?:my\s+)?(.+?)"
    r"(?:\s+(?:app|application|website|site|page|program))?$", _I)
_STRICT_OPEN_VERBS = {"open", "launch", "run"}

_DANGEROUS = re.compile(
    r"^(?:delete|remove|erase|wipe|format|kill|terminate|uninstall|install|download|execute|run|"
    r"shut ?down|restart|reboot|log ?off|sign out|hibernate|hack|disable|enable|modify|rename|move|"
    r"copy|overwrite|type|press|click|"
    r"put (?:the |my )?(?:computer|pc|laptop) to sleep|lock (?:the |my )?(?:computer|pc|screen)|"
    r"send (?:an? |the )?(?:e-?mail|message|text|whatsapp|sms|mail)|"
    r"change (?:the |my )?(?:registry|password|settings)|"
    r"create (?:an? |the )?(?:file|folder|directory|script)|"
    r"edit (?:the |my )?(?:file|registry)|"
    r"turn off (?:the |my )?(?:computer|pc|laptop|wifi|wi-fi|firewall|antivirus)|"
    r"(?:cmd|powershell|bash|sudo|regedit)\b)", _I)

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

UNSUPPORTED_MESSAGE = (
    "I'm sorry, that action isn't supported. For safety I only perform a short list of approved "
    "actions such as opening approved websites and applications, searching Google, telling the "
    "time, and showing system information."
)


class CommandRouter:
    """Classify user text and execute only allowlisted actions."""

    def __init__(self, get_name: Callable[[], str] = lambda: "Jarvis") -> None:
        self._get_name = get_name

    # ---- text normalisation -------------------------------------------
    def _clean(self, text: str) -> str:
        name = re.escape((self._get_name() or "jarvis").strip())
        t = text.replace("\u2019", "'").strip()
        for _ in range(5):
            before = t
            t = re.sub(rf"^(?:(?:hey|hi|ok|okay)\s+)?{name}\b[\s,.:;!?\-]*", "", t, flags=_I)
            t = _POLITE_PREFIX.sub("", t)
            if t == before:
                break
        t = re.sub(rf",\s*{name}\s*[.!?]*$", "", t, flags=_I)
        t = _POLITE_SUFFIX.sub("", t.strip().rstrip(".!?,;: "))
        return re.sub(r"\s+", " ", t.strip().rstrip(".!?,;: "))

    # ---- classification -----------------------------------------------
    def classify(self, text: str) -> Command:
        """Turn free text into a structured Command (never executes anything)."""
        raw = text.strip()
        t = self._clean(raw)
        if not t:
            return Command(CommandType.CHAT, raw=raw)

        def action(name: str, arg: str = "") -> Command:
            return Command(CommandType.SAFE_ACTION, name, arg, raw)

        names = "|".join(re.escape(n) for n in {"jarvis", (self._get_name() or "jarvis").strip().lower()})
        if (_EXIT_GOODBYE.match(t)
                or re.match(rf"^(?:exit|quit)(?: the)?(?: {names}| assistant| program| app| application)$", t, _I)
                or re.match(rf"^(?:close|shut ?down|turn off|stop|terminate|end)(?: the)? "
                            rf"(?:{names}|assistant|program|app|application|yourself)$", t, _I)):
            return action("exit_app")
        if _STOP.match(t):
            return action("stop_speaking")

        m = _REMEMBER.match(t)
        if m:
            content = m.group(1).strip()
            if content.lower().startswith("to "):
                content = "Reminder: " + content
            return Command(CommandType.MEMORY_SAVE, argument=content, raw=raw)
        if _FORGET.match(t):
            return Command(CommandType.MEMORY_FORGET, raw=raw)
        if _RECALL_ALL.match(t):
            return Command(CommandType.MEMORY_RECALL, raw=raw)
        m = _RECALL_TOPIC.match(t)
        if m and m.group(1).strip().lower() not in ("me", "you"):
            return Command(CommandType.MEMORY_RECALL, argument=m.group(1).strip(), raw=raw)

        if _CAPABILITIES.match(t):
            return action("capabilities")
        if _DATETIME.match(t):
            return action("get_datetime")
        if _TIME.match(t):
            return action("get_time")
        if _DATE.match(t):
            return action("get_date")
        if _SYSINFO.match(t):
            return action("system_info")

        m = _SEARCH.match(t)
        if m:
            return action("search_google", m.group(1).strip())

        m = _OPEN.match(t)
        if m:
            verb, target = m.group(1).lower(), m.group(2).strip()
            site = safe_actions.resolve_site(target)
            if site:
                return action("open_site", site)
            app = safe_actions.resolve_app(target)
            if app:
                return action("open_app", app)
            if "." in target or " dot " in target.lower():
                if safe_actions.normalize_website(target):
                    return action("open_website", target)
            if verb in _STRICT_OPEN_VERBS:
                return Command(CommandType.UNSUPPORTED, raw=raw,
                               reason=f"'{target}' is not an approved site or application")
            # soft verbs such as "show me how to ..." fall through to normal chat

        if _DANGEROUS.match(t):
            return Command(CommandType.UNSUPPORTED, raw=raw, reason="potentially dangerous request")
        return Command(CommandType.CHAT, raw=raw)

    def unsupported_reply(self, command: Command) -> str:
        """Friendly message for blocked commands."""
        if command.reason.endswith("is not an approved site or application"):
            apps = ", ".join(v[0] for v in safe_actions.APP_ALLOWLIST.values())
            return ("I can only open approved applications (" + apps + ") and websites by name or "
                    "address, so I can't do that.")
        return UNSUPPORTED_MESSAGE

    # ---- validated execution ------------------------------------------
    def execute(self, command: Command) -> ActionResult:
        """Run a SAFE_ACTION command after re-validating it against the allowlist."""
        if command.type is not CommandType.SAFE_ACTION:
            return ActionResult(False, UNSUPPORTED_MESSAGE)
        action = SAFE_ACTIONS.get(command.action)
        if action is None:
            logger.warning("Blocked unknown action %r", command.action)
            return ActionResult(False, UNSUPPORTED_MESSAGE)
        argument = command.argument.strip()
        if len(argument) > 200 or _CONTROL_CHARS.search(argument):
            logger.warning("Blocked action %s: invalid argument", action.name)
            return ActionResult(False, "That request contains something I can't safely process.")
        if action.needs_argument and not argument:
            return ActionResult(False, "I need a little more detail to do that.")
        try:
            result = action.handler(argument)
        except Exception:
            logger.exception("Safe action %s crashed", action.name)
            return ActionResult(False, "That action failed unexpectedly.")
        logger.info("Executed safe action %s (success=%s)", action.name, result.success)
        return result
