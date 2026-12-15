#!/usr/bin/env python3
"""JARVIS AI Assistant - entry point.

Run with:  python main.py
See README_TUTORIAL.txt for full setup instructions.
"""
from __future__ import annotations

import logging
import sys
import tkinter as tk
from tkinter import messagebox

from app.assistant import Assistant
from app.command_router import CommandRouter
from app.config import DATA_DIR, DB_PATH, LOGS_DIR, SettingsStore, get_api_key, load_environment
from app.database import Database
from app.gui import JarvisGUI
from app.llm_service import GroqProvider, LLMService
from app.memory import MemoryManager
from app.speech_to_text import SpeechListener
from app.text_to_speech import TextToSpeechEngine
from app.utils import setup_logging

logger = logging.getLogger(__name__)


def main() -> int:
    setup_logging(LOGS_DIR)
    logger.info("Starting JARVIS AI Assistant")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    env_found = load_environment()
    if not env_found:
        logger.warning(".env file not found; copy .env.example to .env and add your Groq API key")

    settings_store = SettingsStore()
    settings = settings_store.load()

    database = Database(DB_PATH)
    memory = MemoryManager(database)
    if not memory.available:
        logger.error("Memory/database unavailable - conversation history will not be saved")

    provider = GroqProvider(api_key_getter=get_api_key, model_getter=lambda: settings.groq_model)
    llm_service = LLMService(provider, get_settings=lambda: settings)
    if not get_api_key():
        logger.warning("GROQ_API_KEY is not set - chat replies will be unavailable until it is configured")

    router = CommandRouter(get_name=lambda: settings.assistant_name)
    assistant = Assistant(memory, router, llm_service, get_settings=lambda: settings)

    listener = SpeechListener(language=settings.speech_language)
    if not listener.is_available():
        logger.warning("Voice input unavailable: %s", listener.unavailable_reason())

    tts = TextToSpeechEngine(rate=settings.speech_rate, volume=settings.speech_volume,
                              voice_id=settings.voice_id)
    if not tts.available:
        logger.warning("Voice output unavailable: %s", tts.unavailable_reason())

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        logger.critical("Could not start the graphical interface: %s", exc)
        print(f"ERROR: Could not start the graphical interface: {exc}\n"
              "A display is required to run JARVIS. If you are on a remote/headless "
              "machine, run this on a normal Windows desktop session instead.")
        return 1

    try:
        JarvisGUI(root, assistant, listener, tts, settings_store, settings, llm_service)
        root.mainloop()
    except Exception as exc:  # last-resort guard so the app never silently crashes
        logger.exception("Fatal error in main loop")
        try:
            messagebox.showerror("JARVIS - Fatal Error",
                                  f"JARVIS ran into an unexpected problem and must close:\n\n{exc}")
        except tk.TclError:
            print(f"FATAL ERROR: {exc}")
        return 1
    finally:
        tts.shutdown()

    logger.info("JARVIS AI Assistant shut down cleanly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
