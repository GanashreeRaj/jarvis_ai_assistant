"""Futuristic Tkinter desktop interface for JARVIS.

All slow work (LLM calls, speech recognition, text-to-speech) happens on
background threads. Threads never touch Tkinter widgets directly - they push
callables onto a queue that the GUI drains on its own event loop via
``after()``, which is the only thread-safe way to update Tkinter.
"""
from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from datetime import datetime
from enum import Enum
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable, Optional

from app.assistant import Assistant
from app.config import AppSettings, SettingsStore
from app.speech_to_text import ListenStatus, SpeechListener
from app.text_to_speech import TextToSpeechEngine
from app.utils import clean_for_speech, extract_after_wake_word

logger = logging.getLogger(__name__)

# ---- Palette ---------------------------------------------------------------
BG = "#070b14"
PANEL = "#0e1526"
PANEL_LIGHT = "#141d33"
BORDER = "#1f2c4a"
ACCENT = "#00d9ff"
ACCENT_DIM = "#0a3f4d"
ACCENT_SOFT = "#0d5f73"
GREEN = "#00ffb3"
RED = "#ff4d6d"
AMBER = "#ffb020"
TEXT = "#e7f1ff"
TEXT_DIM = "#6c85ad"
USER_BUBBLE = "#152238"
ASSIST_BUBBLE = "#0a1c2b"

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"


class AssistantState(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    ERROR = "ERROR"


_STATE_COLORS = {
    AssistantState.IDLE: TEXT_DIM,
    AssistantState.LISTENING: ACCENT,
    AssistantState.THINKING: AMBER,
    AssistantState.SPEAKING: GREEN,
    AssistantState.ERROR: RED,
}


def _run_async(fn: Callable, *args, **kwargs) -> None:
    threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True).start()


class RoundedButton(tk.Canvas):
    """A flat, hover-highlighted button drawn on a Canvas (rounded look)."""

    def __init__(self, parent, text: str, command: Callable[[], None],
                 width: int = 150, height: int = 40, bg: str = PANEL_LIGHT,
                 fg: str = TEXT, hover_bg: str = ACCENT_DIM, accent: str = ACCENT,
                 font_size: int = 10) -> None:
        super().__init__(parent, width=width, height=height, bg=parent["bg"],
                          highlightthickness=0, cursor="hand2")
        self._bg, self._hover_bg, self._fg, self._accent = bg, hover_bg, fg, accent
        self._enabled = True
        self._text = text
        self._font = tkfont.Font(family=FONT_FAMILY, size=font_size, weight="bold")
        self._w, self._h = width, height
        self._draw(bg)
        self.bind("<Enter>", lambda _e: self._enabled and self._draw(self._hover_bg))
        self.bind("<Leave>", lambda _e: self._enabled and self._draw(self._bg))
        self.bind("<Button-1>", lambda _e: self._enabled and command())

    def _draw(self, bg: str) -> None:
        self.delete("all")
        r = min(14, self._h // 2)
        self._round_rect(1, 1, self._w - 1, self._h - 1, r, fill=bg, outline=self._accent, width=1)
        self.create_text(self._w // 2, self._h // 2, text=self._text, fill=self._fg, font=self._font)

    def _round_rect(self, x1, y1, x2, y2, r, **kw) -> None:
        points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
                  x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        self.create_polygon(points, smooth=True, **kw)

    def set_text(self, text: str) -> None:
        self._text = text
        self._draw(self._bg)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._draw(self._bg if enabled else "#0a0f1c")
        self.configure(cursor="hand2" if enabled else "arrow")


class StatusOrb(tk.Canvas):
    """Circular status indicator with a soft pulse animation while active."""

    def __init__(self, parent, size: int = 120) -> None:
        super().__init__(parent, width=size, height=size, bg=parent["bg"], highlightthickness=0)
        self._size = size
        self._state = AssistantState.IDLE
        self._phase = 0
        self._after_id: Optional[str] = None
        self._draw()
        self._animate()

    def set_state(self, state: AssistantState) -> None:
        self._state = state

    def _draw(self) -> None:
        self.delete("all")
        s = self._size
        cx = cy = s / 2
        color = _STATE_COLORS[self._state]
        pulse = 1.0
        if self._state in (AssistantState.LISTENING, AssistantState.THINKING, AssistantState.SPEAKING):
            import math
            pulse = 1.0 + 0.08 * math.sin(self._phase / 6)
        outer = (s / 2 - 4) * pulse
        self.create_oval(cx - outer, cy - outer, cx + outer, cy + outer, outline=color, width=2)
        mid = outer * 0.72
        self.create_oval(cx - mid, cy - mid, cx + mid, cy + mid, outline=color, width=1)
        core = outer * 0.4
        self.create_oval(cx - core, cy - core, cx + core, cy + core, fill=color, outline="")
        self.create_text(cx, s - 10, text=self._state.value, fill=color,
                          font=(FONT_FAMILY, 9, "bold"))

    def _animate(self) -> None:
        self._phase += 1
        self._draw()
        self._after_id = self.after(70, self._animate)

    def destroy(self) -> None:
        if self._after_id:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
        super().destroy()


class JarvisGUI:
    """Main application window."""

    def __init__(
        self,
        root: tk.Tk,
        assistant: Assistant,
        listener: SpeechListener,
        tts: TextToSpeechEngine,
        settings_store: SettingsStore,
        settings: AppSettings,
        llm_service,
    ) -> None:
        self.root = root
        self.assistant = assistant
        self.listener = listener
        self.tts = tts
        self.settings_store = settings_store
        self.settings = settings
        self.llm_service = llm_service

        self._ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._state = AssistantState.IDLE
        self._continuous_listen = False
        self._listen_generation = 0
        self._busy = False

        self._build_window()
        self._build_layout()
        self._poll_queue()
        self._refresh_llm_status_async()
        self.root.after(300, self._start_wake_loop)
        self._log(f"{self.settings.assistant_name} initialized. Type or speak to begin.")
        if not self.listener.is_available():
            self._log(f"Voice input unavailable ({self.listener.unavailable_reason()}); use text input.", "warn")
        if not self.tts.available:
            self._log(f"Voice output unavailable ({self.tts.unavailable_reason()}).", "warn")

    # ---- window scaffolding --------------------------------------------
    def _build_window(self) -> None:
        self.root.title(f"{self.settings.assistant_name} - AI Assistant")
        self.root.geometry("1000x720")
        self.root.minsize(820, 600)
        self.root.configure(bg=BG)
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TScale", background=PANEL, troughcolor=BORDER)
        style.configure("Vertical.TScrollbar", background=PANEL_LIGHT, troughcolor=BG,
                         bordercolor=BG, arrowcolor=TEXT_DIM)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        self._build_header(self.root)
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._build_chat_area(left)
        self._build_input_bar(left)

        right = tk.Frame(body, bg=BG, width=280)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_propagate(False)
        self._build_status_panel(right)
        self._build_controls_panel(right)
        self._build_settings_panel(right)
        self._build_log_panel(right)

    def _panel(self, parent, title: str) -> tk.Frame:
        card = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", pady=(0, 10))
        tk.Label(card, text=title, bg=PANEL, fg=ACCENT,
                  font=(FONT_FAMILY, 10, "bold")).pack(anchor="w", padx=12, pady=(10, 4))
        return card

    def _build_header(self, parent) -> None:
        header = tk.Frame(parent, bg=BG, height=64)
        header.pack(fill="x", padx=16, pady=(14, 8))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text=self.settings.assistant_name.upper(), bg=BG, fg=ACCENT,
                  font=(FONT_FAMILY, 22, "bold")).pack(side="left")
        tk.Label(left, text="  AI ASSISTANT", bg=BG, fg=TEXT_DIM,
                  font=(FONT_FAMILY, 12)).pack(side="left", padx=(2, 0))
        right = tk.Frame(header, bg=BG)
        right.pack(side="right")
        self._llm_dot = tk.Canvas(right, width=12, height=12, bg=BG, highlightthickness=0)
        self._llm_dot.pack(side="left", padx=(0, 6))
        self._llm_dot_id = self._llm_dot.create_oval(1, 1, 11, 11, fill=TEXT_DIM, outline="")
        self._llm_label = tk.Label(right, text="Checking AI service...", bg=BG, fg=TEXT_DIM,
                                    font=(FONT_FAMILY, 10))
        self._llm_label.pack(side="left")

    def _build_chat_area(self, parent) -> None:
        card = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True)
        canvas = tk.Canvas(card, bg=PANEL, highlightthickness=0)
        scrollbar = ttk.Scrollbar(card, orient="vertical", command=canvas.yview)
        self._chat_inner = tk.Frame(canvas, bg=PANEL)
        self._chat_inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self._chat_inner, anchor="nw", width=1)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(1, width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True, padx=(2, 0), pady=2)
        scrollbar.pack(side="right", fill="y")

        def _wheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _wheel)
        self._chat_canvas = canvas

    def _add_bubble(self, sender: str, text: str, tag: str) -> None:
        colors = {"user": (USER_BUBBLE, ACCENT, "You"), "assistant": (ASSIST_BUBBLE, GREEN, self.settings.assistant_name),
                  "system": (PANEL_LIGHT, AMBER, "System")}
        bubble_bg, name_color, label = colors.get(tag, colors["system"])
        row = tk.Frame(self._chat_inner, bg=PANEL)
        row.pack(fill="x", padx=12, pady=6, anchor="e" if tag == "user" else "w")
        bubble = tk.Frame(row, bg=bubble_bg, highlightbackground=BORDER, highlightthickness=1)
        bubble.pack(anchor="e" if tag == "user" else "w")
        header = tk.Frame(bubble, bg=bubble_bg)
        header.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(header, text=label, bg=bubble_bg, fg=name_color,
                  font=(FONT_FAMILY, 9, "bold")).pack(side="left")
        tk.Label(header, text=datetime.now().strftime("%H:%M"), bg=bubble_bg, fg=TEXT_DIM,
                  font=(FONT_FAMILY, 8)).pack(side="left", padx=(8, 0))
        msg = tk.Label(bubble, text=text, bg=bubble_bg, fg=TEXT, font=(FONT_FAMILY, 11),
                        wraplength=520, justify="left", anchor="w")
        msg.pack(fill="x", padx=10, pady=(2, 8))
        self.root.after(10, lambda: self._chat_canvas.yview_moveto(1.0))

    def _build_input_bar(self, parent) -> None:
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", pady=(10, 0))
        entry_frame = tk.Frame(bar, bg=PANEL_LIGHT, highlightbackground=BORDER, highlightthickness=1)
        entry_frame.pack(side="left", fill="x", expand=True, ipady=8)
        self._entry_var = tk.StringVar()
        self._entry = tk.Entry(entry_frame, textvariable=self._entry_var, bg=PANEL_LIGHT, fg=TEXT,
                                insertbackground=ACCENT, relief="flat", font=(FONT_FAMILY, 12))
        self._entry.pack(fill="x", padx=12)
        self._entry.bind("<Return>", lambda _e: self._on_send())
        self._mic_btn = RoundedButton(bar, "MIC", self._on_mic_click, width=64, height=40)
        self._mic_btn.pack(side="left", padx=(8, 0))
        self._send_btn = RoundedButton(bar, "SEND", self._on_send, width=90, height=40,
                                        bg=ACCENT_SOFT, accent=ACCENT)
        self._send_btn.pack(side="left", padx=(8, 0))

    def _build_status_panel(self, parent) -> None:
        card = self._panel(parent, "STATUS")
        orb_row = tk.Frame(card, bg=PANEL)
        orb_row.pack(pady=(0, 6))
        self._orb = StatusOrb(orb_row, size=110)
        self._orb.pack()
        grid = tk.Frame(card, bg=PANEL)
        grid.pack(fill="x", padx=12, pady=(0, 12))
        self._listen_label = self._status_row(grid, "Listening", 0)
        self._speak_label = self._status_row(grid, "Speaking", 1)
        self._mic_label = self._status_row(grid, "Microphone", 2)

    def _status_row(self, parent, label: str, row: int) -> tk.Label:
        tk.Label(parent, text=label, bg=PANEL, fg=TEXT_DIM,
                  font=(FONT_FAMILY, 9)).grid(row=row, column=0, sticky="w", pady=2)
        value = tk.Label(parent, text="Off", bg=PANEL, fg=TEXT_DIM, font=(FONT_FAMILY, 9, "bold"))
        value.grid(row=row, column=1, sticky="e", pady=2)
        parent.columnconfigure(1, weight=1)
        return value

    def _build_controls_panel(self, parent) -> None:
        card = self._panel(parent, "CONTROLS")
        wrap = tk.Frame(card, bg=PANEL)
        wrap.pack(fill="x", padx=12, pady=(0, 12))
        self._listen_toggle = RoundedButton(wrap, "Start Listening", self._toggle_continuous_listen,
                                             width=228, height=36, bg=ACCENT_SOFT)
        self._listen_toggle.pack(fill="x", pady=3)
        RoundedButton(wrap, "Stop Speaking", self._on_stop_speaking, width=228, height=36).pack(fill="x", pady=3)
        RoundedButton(wrap, "Clear Conversation", self._on_clear_conversation, width=228, height=36).pack(fill="x", pady=3)
        RoundedButton(wrap, "Clear Memory", self._on_clear_memory, width=228, height=36,
                       bg="#2a1220", accent=RED).pack(fill="x", pady=3)

    def _build_settings_panel(self, parent) -> None:
        card = self._panel(parent, "SETTINGS")
        wrap = tk.Frame(card, bg=PANEL)
        wrap.pack(fill="x", padx=12, pady=(0, 12))

        self._wake_var = tk.BooleanVar(value=self.settings.wake_word_enabled)
        tk.Checkbutton(wrap, text="Wake word (\"Jarvis\")", variable=self._wake_var, bg=PANEL, fg=TEXT,
                        selectcolor=PANEL_LIGHT, activebackground=PANEL, activeforeground=TEXT,
                        font=(FONT_FAMILY, 9), command=self._on_settings_changed).pack(anchor="w", pady=2)

        self._autospeak_var = tk.BooleanVar(value=self.settings.auto_speak)
        tk.Checkbutton(wrap, text="Auto-speak replies", variable=self._autospeak_var, bg=PANEL, fg=TEXT,
                        selectcolor=PANEL_LIGHT, activebackground=PANEL, activeforeground=TEXT,
                        font=(FONT_FAMILY, 9), command=self._on_settings_changed).pack(anchor="w", pady=2)

        tk.Label(wrap, text="Speech rate", bg=PANEL, fg=TEXT_DIM, font=(FONT_FAMILY, 9)).pack(anchor="w", pady=(6, 0))
        self._rate_var = tk.IntVar(value=self.settings.speech_rate)
        ttk.Scale(wrap, from_=80, to=300, variable=self._rate_var, orient="horizontal",
                  command=lambda _v: self._on_settings_changed()).pack(fill="x")

        tk.Label(wrap, text="Speech volume", bg=PANEL, fg=TEXT_DIM, font=(FONT_FAMILY, 9)).pack(anchor="w", pady=(6, 0))
        self._volume_var = tk.DoubleVar(value=self.settings.speech_volume)
        ttk.Scale(wrap, from_=0.0, to=1.0, variable=self._volume_var, orient="horizontal",
                  command=lambda _v: self._on_settings_changed()).pack(fill="x")

        tk.Label(wrap, text="History size", bg=PANEL, fg=TEXT_DIM, font=(FONT_FAMILY, 9)).pack(anchor="w", pady=(6, 0))
        self._history_var = tk.IntVar(value=self.settings.history_size)
        ttk.Scale(wrap, from_=0, to=30, variable=self._history_var, orient="horizontal",
                  command=lambda _v: self._on_settings_changed()).pack(fill="x")

        tk.Label(wrap, text="Groq model", bg=PANEL, fg=TEXT_DIM, font=(FONT_FAMILY, 9)).pack(anchor="w", pady=(6, 0))
        self._model_var = tk.StringVar(value=self.settings.groq_model)
        model_entry = tk.Entry(wrap, textvariable=self._model_var, bg=PANEL_LIGHT, fg=TEXT,
                                insertbackground=ACCENT, relief="flat", font=(FONT_FAMILY, 9))
        model_entry.pack(fill="x", ipady=4, pady=(0, 2))
        model_entry.bind("<FocusOut>", lambda _e: self._on_settings_changed())
        model_entry.bind("<Return>", lambda _e: self._on_settings_changed())

    def _build_log_panel(self, parent) -> None:
        card = self._panel(parent, "ACTIVITY LOG")
        wrap = tk.Frame(card, bg=PANEL)
        wrap.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._log_text = tk.Text(wrap, height=8, bg="#060a12", fg=TEXT_DIM, relief="flat",
                                  font=(MONO_FAMILY, 8), wrap="word", state="disabled")
        self._log_text.tag_configure("warn", foreground=AMBER)
        self._log_text.tag_configure("error", foreground=RED)
        self._log_text.tag_configure("ok", foreground=GREEN)
        self._log_text.pack(fill="both", expand=True)

    # ---- thread-safe UI queue ------------------------------------------
    def _poll_queue(self) -> None:
        try:
            while True:
                self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(50, self._poll_queue)

    def _post(self, fn: Callable[[], None]) -> None:
        self._ui_queue.put(fn)

    def _log(self, message: str, level: str = "info") -> None:
        def do() -> None:
            self._log_text.configure(state="normal")
            ts = datetime.now().strftime("%H:%M:%S")
            self._log_text.insert("end", f"[{ts}] {message}\n", level if level != "info" else "")
            self._log_text.see("end")
            self._log_text.configure(state="disabled")
        self._post(do)
        getattr(logger, {"warn": "warning", "error": "error"}.get(level, "info"))(message)

    # ---- state / status --------------------------------------------------
    def _set_state(self, state: AssistantState) -> None:
        self._state = state
        self._orb.set_state(state)
        self._listen_label.configure(
            text="Yes" if state == AssistantState.LISTENING else "No",
            fg=ACCENT if state == AssistantState.LISTENING else TEXT_DIM)
        self._speak_label.configure(
            text="Yes" if state == AssistantState.SPEAKING else "No",
            fg=GREEN if state == AssistantState.SPEAKING else TEXT_DIM)

    def _refresh_llm_status_async(self) -> None:
        _run_async(self._refresh_llm_status)

    def _refresh_llm_status(self) -> None:
        status, detail = self.llm_service.check_status()
        color = {"ONLINE": GREEN, "NO API KEY": AMBER, "RATE LIMITED": AMBER}.get(status, RED)

        def do() -> None:
            self._llm_dot.itemconfigure(self._llm_dot_id, fill=color)
            self._llm_label.configure(text=f"LLM: {status}", fg=color)
            if status != "ONLINE":
                self._log(f"AI service status: {status} ({detail})", "warn")
        self._post(do)

    def _refresh_mic_status(self) -> None:
        ok = self.listener.is_available()
        self._mic_label.configure(text="Ready" if ok else "Unavailable", fg=GREEN if ok else RED)

    # ---- send / receive ---------------------------------------------------
    def _on_send(self) -> None:
        text = self._entry_var.get().strip()
        if not text or self._busy:
            return
        self._entry_var.set("")
        self._submit(text)

    def _submit(self, text: str) -> None:
        self._add_bubble("user", text, "user")
        self._busy = True
        self._set_state(AssistantState.THINKING)
        _run_async(self._process, text)

    def _process(self, text: str) -> None:
        reply = self.assistant.handle(text)

        def do() -> None:
            self._add_bubble("assistant", reply.text, "assistant")
            self._busy = False
            if reply.is_error:
                self._log(reply.text, "error")
            if reply.stop_speech:
                self.tts.stop()
            if self._autospeak_var.get() and not reply.stop_speech:
                self._speak(reply.text)
            else:
                self._set_state(AssistantState.IDLE)
            if reply.exit_requested:
                self.root.after(900, self._on_close)
        self._post(do)

    def _speak(self, text: str) -> None:
        spoken = clean_for_speech(text)
        if not spoken or not self.tts.available:
            self._set_state(AssistantState.IDLE)
            return
        self._set_state(AssistantState.SPEAKING)
        self.tts.speak(spoken)

    # ---- microphone ---------------------------------------------------
    def _on_mic_click(self) -> None:
        if self._busy or self._state == AssistantState.LISTENING:
            return
        if not self.listener.is_available():
            self._log(f"Microphone unavailable: {self.listener.unavailable_reason()}", "warn")
            return
        self._set_state(AssistantState.LISTENING)
        _run_async(self._listen_and_submit)

    def _listen_and_submit(self) -> None:
        result = self.listener.listen_once()

        def do() -> None:
            self._refresh_mic_status()
            if result.status == ListenStatus.OK and result.text:
                self._submit(result.text)
            else:
                self._set_state(AssistantState.IDLE)
                if result.message:
                    self._log(result.message, "warn")
        self._post(do)

    def _toggle_continuous_listen(self) -> None:
        self._continuous_listen = not self._continuous_listen
        self._listen_toggle.set_text("Stop Listening" if self._continuous_listen else "Start Listening")
        self._log("Continuous listening " + ("enabled" if self._continuous_listen else "disabled"))

    # ---- wake word loop --------------------------------------------------
    def _start_wake_loop(self) -> None:
        self._refresh_mic_status()
        _run_async(self._wake_loop, self._listen_generation)

    def _wake_loop(self, generation: int) -> None:
        while generation == self._listen_generation:
            if not (self._wake_var.get() and self._continuous_listen) or self._busy \
                    or self._state != AssistantState.IDLE or not self.listener.is_available():
                threading.Event().wait(0.4)
                continue
            self._post(lambda: self._set_state(AssistantState.LISTENING))
            result = self.listener.listen_once(timeout=4.0, phrase_time_limit=8.0)
            if generation != self._listen_generation:
                return
            if result.status == ListenStatus.OK and result.text:
                command_text = extract_after_wake_word(result.text, self.settings.assistant_name)
                if command_text is None:
                    self._post(lambda: self._set_state(AssistantState.IDLE))
                    continue
                if command_text:
                    self._post(lambda t=command_text: self._submit(t))
                else:
                    self._post(lambda: (self._set_state(AssistantState.IDLE),
                                         self._log("Wake word heard - listening for a command...")))
            else:
                self._post(lambda: self._set_state(AssistantState.IDLE))

    # ---- controls -----------------------------------------------------
    def _on_stop_speaking(self) -> None:
        self.tts.stop()
        self._set_state(AssistantState.IDLE)
        self._log("Speech stopped.")

    def _on_clear_conversation(self) -> None:
        for child in list(self._chat_inner.winfo_children()):
            child.destroy()
        self.assistant.memory.clear_messages()
        self._log("Conversation cleared.")

    def _on_clear_memory(self) -> None:
        ok = self.assistant.memory.clear_memory()
        self._log("Memory cleared." if ok else "Could not clear memory.", "ok" if ok else "error")

    def _on_settings_changed(self) -> None:
        self.settings = AppSettings(
            assistant_name=self.settings.assistant_name,
            groq_model=self._model_var.get(),
            speech_rate=int(self._rate_var.get()),
            speech_volume=float(self._volume_var.get()),
            voice_id=self.settings.voice_id,
            wake_word_enabled=bool(self._wake_var.get()),
            history_size=int(self._history_var.get()),
            auto_speak=bool(self._autospeak_var.get()),
            speech_language=self.settings.speech_language,
        ).validated()
        self.tts.update_settings(rate=self.settings.speech_rate, volume=self.settings.speech_volume)
        self.settings_store.save(self.settings)

    def _on_close(self) -> None:
        self._listen_generation += 1
        self.tts.shutdown()
        self.root.after(150, self.root.destroy)
