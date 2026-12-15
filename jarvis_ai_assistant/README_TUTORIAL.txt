================================================================================
 JARVIS AI ASSISTANT - COMPLETE BEGINNER TUTORIAL
================================================================================
This guide assumes only basic Python knowledge. Follow it top to bottom the
first time. Every command shown is for Windows 10/11 using PowerShell inside
VS Code.

--------------------------------------------------------------------------------
 TABLE OF CONTENTS
--------------------------------------------------------------------------------
 1. Project overview
 2. Features
 3. Folder structure
 4. Software requirements
 5. Installing Python
 6. Opening the project in VS Code
 7. Creating a virtual environment
 8. Installing dependencies
 9. Configuring the .env file
10. Getting a Groq API key
11. Setting up your microphone
12. Running JARVIS
13. How wake-word detection works
14. How voice recognition works
15. How LLM communication works
16. How memory works
17. How the safe command router works
18. How to add a new safe command
19. How to change the JARVIS personality
20. How to change the AI model
21. How to run the tests
22. Troubleshooting
23. Common errors and fixes
24. Security notes
25. Future upgrade ideas

--------------------------------------------------------------------------------
 1. PROJECT OVERVIEW
--------------------------------------------------------------------------------
JARVIS AI Assistant is a desktop AI assistant for Windows, inspired by Iron
Man's JARVIS. You can talk to it or type to it. It listens for the wake word
"Jarvis", understands your request, answers using an AI language model
(Groq), remembers things you ask it to remember, and can perform a small set
of safe actions such as opening approved websites or telling you the time.

It intentionally does NOT let the AI run arbitrary commands on your computer.
Every action it can perform is hard-coded and reviewed by a human (you) - the
AI can only ever pick from that fixed list, never invent new commands.

--------------------------------------------------------------------------------
 2. FEATURES
--------------------------------------------------------------------------------
- Voice input with wake-word detection ("Jarvis")
- Text input fallback (works even with no microphone)
- Natural text-to-speech responses, non-blocking (GUI never freezes)
- Groq-powered conversational AI with memory-aware context
- Local SQLite storage for conversation history and long-term memory
- A safe, allowlisted command router (cannot execute arbitrary code)
- A futuristic dark-themed Tkinter GUI with live status indicators
- Adjustable settings (speech rate/volume, model, wake word, history size)
- Full application + error logging (never logs your API key)
- Automated tests that do not need a real API key

--------------------------------------------------------------------------------
 3. FOLDER STRUCTURE
--------------------------------------------------------------------------------
jarvis_ai_assistant/
|
|-- main.py                  Entry point - run this file
|-- requirements.txt         Python dependencies
|-- .env.example             Template for your secret API key
|-- README_TUTORIAL.txt      This file
|-- CLAUDE_PROMPT.txt        Reusable prompt for upgrading this project with Claude
|-- .gitignore                Keeps secrets and local data out of Git
|-- pytest.ini                Test configuration
|
|-- app/
|   |-- __init__.py
|   |-- gui.py                Tkinter interface
|   |-- assistant.py          Orchestrates memory + router + LLM
|   |-- config.py             Paths, .env loading, settings
|   |-- database.py           Low-level SQLite access
|   |-- memory.py             High-level memory operations
|   |-- llm_service.py        Groq API client
|   |-- personality.py        JARVIS system prompt
|   |-- speech_to_text.py     Microphone + speech recognition
|   |-- text_to_speech.py     Non-blocking speech output
|   |-- command_router.py     Classifies text, executes safe actions only
|   |-- safe_actions.py       The allowlist of everything JARVIS can do
|   \-- utils.py               Logging, redaction, text helpers
|
|-- data/                     SQLite database + settings.json (created at runtime)
|-- logs/                     Application logs (created at runtime)
\-- tests/
    |-- __init__.py
    |-- test_database.py
    |-- test_memory.py
    \-- test_command_router.py

--------------------------------------------------------------------------------
 4. SOFTWARE REQUIREMENTS
--------------------------------------------------------------------------------
- Windows 10 or 11
- Python 3.10, 3.11, or 3.12 (64-bit recommended)
- Visual Studio Code
- A working microphone and speakers (optional - text mode works without them)
- A free Groq API key (for the AI replies - the app still runs without one,
  but the AI chat feature will tell you it's unavailable)
- Internet connection (only needed for AI replies and speech recognition;
  everything else works offline)

--------------------------------------------------------------------------------
 5. INSTALLING PYTHON
--------------------------------------------------------------------------------
1. Go to https://www.python.org/downloads/windows/
2. Download the latest Python 3.12 (or 3.11/3.10) 64-bit installer.
3. Run the installer.
   IMPORTANT: Check the box "Add python.exe to PATH" before clicking Install.
4. After installing, open a NEW PowerShell window and check it worked:

       python --version

   You should see something like "Python 3.12.4".

--------------------------------------------------------------------------------
 6. OPENING THE PROJECT IN VS CODE
--------------------------------------------------------------------------------
1. Extract the jarvis_ai_assistant.zip file somewhere easy to find, e.g.
   C:\Users\YourName\Documents\jarvis_ai_assistant
2. Open VS Code.
3. Go to File > Open Folder... and select the extracted jarvis_ai_assistant
   folder (the one that directly contains main.py).
4. If VS Code asks to install the Python extension, install it.
5. Open a terminal inside VS Code: Terminal > New Terminal (or Ctrl+`).
   Make sure the terminal is PowerShell (shown in the terminal's dropdown).

--------------------------------------------------------------------------------
 7. CREATING A VIRTUAL ENVIRONMENT
--------------------------------------------------------------------------------
A virtual environment keeps this project's Python packages separate from the
rest of your system. In the VS Code terminal, from the jarvis_ai_assistant
folder, run:

       python -m venv venv

This creates a "venv" folder. Now activate it:

       .\venv\Scripts\Activate.ps1

Your terminal prompt should now start with "(venv)". VS Code may also prompt
"Select interpreter" - if so, choose the one inside .\venv\.

If you get a red error mentioning "execution of scripts is disabled" - see
section 22 (Troubleshooting) for the fix; it's a common, easy-to-solve issue.

--------------------------------------------------------------------------------
 8. INSTALLING DEPENDENCIES
--------------------------------------------------------------------------------
With the virtual environment active ("(venv)" showing in the prompt), run:

       pip install -r requirements.txt

What each major dependency is for:
  python-dotenv     Loads your API key from the .env file
  requests          Talks to the Groq API over HTTPS
  SpeechRecognition Converts microphone audio into text
  PyAudio           Lets SpeechRecognition access your microphone on Windows
  pyttsx3           Converts JARVIS's text replies into spoken audio
  psutil            Reads CPU/memory/battery info for "system info"
  pytest            Runs the automated test suite

If PyAudio fails to install (rare, usually on very old pip versions), first
upgrade pip, then try again:

       python -m pip install --upgrade pip
       pip install -r requirements.txt

If it still fails, JARVIS will still run in text-only mode - voice input
just won't be available until PyAudio is fixed (see Troubleshooting).

--------------------------------------------------------------------------------
 9. CONFIGURING THE .env FILE
--------------------------------------------------------------------------------
1. In the jarvis_ai_assistant folder, find the file named ".env.example".
2. Make a copy of it in the SAME folder and rename the copy to exactly:

       .env

   (In VS Code: right-click .env.example > Copy, then right-click the folder
   > Paste, then rename the new file to ".env".)
   In PowerShell you can instead run:

       Copy-Item .env.example .env

3. Open .env in VS Code. It looks like this:

       GROQ_API_KEY=your_groq_api_key_here

4. Replace "your_groq_api_key_here" with your real key (see next section),
   with no quotes and no spaces, then save the file.

The .env file is listed in .gitignore, so it will never be committed to Git
or shared accidentally.

--------------------------------------------------------------------------------
 10. GETTING A GROQ API KEY
--------------------------------------------------------------------------------
1. Go to https://console.groq.com/keys
2. Sign up or log in (free).
3. Click "Create API Key", give it any name, and copy the key it shows you
   (it starts with "gsk_"). You will only see it once - copy it now.
4. Paste it into your .env file as described in section 9.

If you skip this step, JARVIS still starts normally. Safe commands (opening
websites, telling the time, etc.) and memory still work. Only the
free-conversation AI replies will tell you the key is missing.

--------------------------------------------------------------------------------
 11. SETTING UP YOUR MICROPHONE
--------------------------------------------------------------------------------
1. Plug in / enable your microphone.
2. Windows Settings > System > Sound > Input - make sure the right device is
   selected and the input level moves when you speak.
3. Windows Settings > Privacy & security > Microphone - make sure "Microphone
   access" is on, and that "Let desktop apps access your microphone" is on.
4. When you first click the MIC button or start listening in JARVIS, Windows
   may show a permission prompt - allow it.

If no microphone is available, JARVIS automatically falls back to text input
- just type in the text box and press Enter or click SEND.

--------------------------------------------------------------------------------
 12. RUNNING JARVIS
--------------------------------------------------------------------------------
With the virtual environment active and your .env configured, run:

       python main.py

A dark, futuristic window should appear. Try typing "what can you do?" in the
text box and pressing Enter, or click the MIC button and say "Jarvis, what
time is it?".

To stop JARVIS, simply close the window (or say "Jarvis, exit").

--------------------------------------------------------------------------------
 13. HOW WAKE-WORD DETECTION WORKS
--------------------------------------------------------------------------------
When "Start Listening" is enabled and the "Wake word" setting is checked,
JARVIS repeatedly records short clips from your microphone and sends them to
the speech recognizer. If your assistant's name (default "Jarvis") appears
in the recognized text, everything AFTER that word is treated as your
command (see app/utils.py: extract_after_wake_word). If you only say
"Jarvis" with nothing after it, JARVIS waits for your next sentence.

This is a simple, always-listening approach - it uses your existing
microphone and does not require a special offline wake-word model, which
keeps the project easy to install. See section 25 for how to upgrade to a
dedicated wake-word engine later.

--------------------------------------------------------------------------------
 14. HOW VOICE RECOGNITION WORKS
--------------------------------------------------------------------------------
app/speech_to_text.py uses the SpeechRecognition library with your default
microphone (PyAudio) to capture a short clip, then sends it to Google's free
public speech recognition endpoint (via SpeechRecognition's built-in
recognize_google method, no separate account/key needed) to turn it into
text. Timeouts, silence, and "could not understand" cases are all handled
and shown as friendly log messages instead of crashing.

--------------------------------------------------------------------------------
 15. HOW LLM COMMUNICATION WORKS
--------------------------------------------------------------------------------
app/llm_service.py defines a small BaseLLMProvider interface and a
GroqProvider implementation that calls Groq's OpenAI-compatible
/chat/completions endpoint over HTTPS using the "requests" library. The
LLMService class builds the actual message list sent to the model: the
JARVIS personality prompt (app/personality.py), any relevant stored
memories, the last few turns of conversation (configurable "History size"),
and your new message. Network timeouts, missing keys, invalid keys, rate
limits and server errors are all caught and turned into a clear spoken/typed
message rather than a crash.

Swapping providers later: implement BaseLLMProvider for the new API (a
single generate() method) and pass it into LLMService in main.py - nothing
else in the app needs to change.

--------------------------------------------------------------------------------
 16. HOW MEMORY WORKS
--------------------------------------------------------------------------------
There are two separate kinds of memory, both stored locally in
data/jarvis.db (SQLite, never sent anywhere except the small "relevant
memories" excerpt sent to Groq as part of a chat request):

  - Conversation history (the "messages" table): every message you and
    JARVIS exchange, used to keep short-term context in chat.
  - Long-term memory (the "memories" table): specific facts you explicitly
    ask JARVIS to remember, e.g. "Jarvis, remember that I prefer Python".

Key functions (app/database.py and app/memory.py):
  save_message(role, content)        store one chat turn
  get_recent_messages(limit)         fetch the last N chat turns
  save_memory(content)               store a long-term fact (skips secrets
                                      and exact duplicates)
  search_memory(query)               keyword-search stored facts
  clear_memory()                     erase all long-term facts
  clear_messages()                   erase chat history

Say "Jarvis, what do you remember about me?" to hear everything stored, or
"Jarvis, forget everything you know about me" to clear it. Both also have
buttons in the GUI's Controls panel. API keys and other secret-looking text
are never stored in the database.

--------------------------------------------------------------------------------
 17. HOW THE SAFE COMMAND ROUTER WORKS
--------------------------------------------------------------------------------
This is the most important safety feature of the project.

app/command_router.py never asks the AI to generate a command. Instead it
uses plain-text pattern matching (regular expressions) to classify what you
said into one of: CHAT, MEMORY_SAVE, MEMORY_RECALL, MEMORY_FORGET,
SAFE_ACTION, or UNSUPPORTED.

Only SAFE_ACTION commands can ever touch your system, and every one of them
must exist in app/safe_actions.py's SAFE_ACTIONS dictionary - a fixed list
written by a human. Executing a command re-validates the action name and its
argument (length limits, no control characters, sites/apps checked against
an allowlist, website addresses checked against a strict pattern that
rejects things like javascript:, executables, or raw IP addresses) before
anything runs. If your request doesn't match a known safe action, or matches
a pattern of something risky (deleting files, running PowerShell, installing
software, etc.), JARVIS replies that the action isn't supported instead of
attempting it.

--------------------------------------------------------------------------------
 18. HOW TO ADD A NEW SAFE COMMAND
--------------------------------------------------------------------------------
Example: adding "Open Netflix".

1. Open app/safe_actions.py.
2. Add an entry to KNOWN_SITES:

       "netflix": ("Netflix", "https://www.netflix.com"),

   (Optionally add aliases like "netflicks" to SITE_ALIASES.)
3. That's it for a website - "open_site" already exists and will now
   recognize "Netflix". Run `python main.py` and try "Jarvis, open Netflix".

For a brand-new KIND of action (not just a new website/app), add a new
handler function near the bottom of safe_actions.py following the existing
pattern (it must return an ActionResult), register it in the SAFE_ACTIONS
dictionary, then teach app/command_router.py's classify() method to
recognize the phrase and return that action's name. Always keep the handler
free of shell execution and validate any argument it accepts.

--------------------------------------------------------------------------------
 19. HOW TO CHANGE THE JARVIS PERSONALITY
--------------------------------------------------------------------------------
Open app/personality.py and edit the text inside build_system_prompt(). This
is the instruction sent to the AI model before every conversation. You can
change the tone, add rules, or give it a different name (the assistant_name
setting is already inserted automatically).

--------------------------------------------------------------------------------
 20. HOW TO CHANGE THE AI MODEL
--------------------------------------------------------------------------------
Either:
  a) In the running app, edit the "Groq model" field in the Settings panel
     and press Tab/Enter - this is saved automatically to
     data/settings.json, or
  b) Edit DEFAULT_MODEL in app/config.py before first run.

See https://console.groq.com/docs/models for currently available model
names.

--------------------------------------------------------------------------------
 21. HOW TO RUN THE TESTS
--------------------------------------------------------------------------------
With the virtual environment active:

       python -m pytest

You should see all tests pass (something like "55 passed"). The tests do
NOT need a real Groq API key or a microphone - they test the database,
memory logic, and the safe command router directly, using temporary
throwaway database files.

To run a single test file:

       python -m pytest tests/test_command_router.py -v

--------------------------------------------------------------------------------
 22. TROUBLESHOOTING
--------------------------------------------------------------------------------
PROBLEM: ".\venv\Scripts\Activate.ps1 cannot be loaded because running
          scripts is disabled on this system"
FIX:     Run PowerShell as your normal user and execute:

           Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned

         Type "Y" if asked, then try activating again. Alternatively, use
         the Command Prompt (cmd) instead of PowerShell and run:

           venv\Scripts\activate.bat

PROBLEM: "python: command not found" / "python is not recognized"
FIX:     Reinstall Python and make sure "Add python.exe to PATH" is checked,
         or use "py" instead of "python" (e.g. "py -m venv venv").

PROBLEM: PyAudio fails to install with a build error.
FIX:     Upgrade pip first: python -m pip install --upgrade pip
         Then retry: pip install -r requirements.txt
         JARVIS will still run in text-only mode if this keeps failing.

PROBLEM: The window opens but nothing happens when I click MIC.
FIX:     Check Windows microphone privacy settings (section 11), and check
         the Activity Log panel in the app for the exact error message.

PROBLEM: JARVIS says the AI service is unavailable / offline.
FIX:     Check your .env file has a real GROQ_API_KEY (section 9-10), check
         your internet connection, and check the colored dot in the top-right
         of the window (green = online).

--------------------------------------------------------------------------------
 23. COMMON ERRORS AND FIXES
--------------------------------------------------------------------------------
"ModuleNotFoundError: No module named 'app'"
    You ran python main.py from the wrong folder. cd into jarvis_ai_assistant
    first (the folder containing main.py).

"ModuleNotFoundError: No module named 'requests'" (or dotenv, etc.)
    Your virtual environment isn't active, or dependencies weren't
    installed. Run: .\venv\Scripts\Activate.ps1  then
    pip install -r requirements.txt

"The AI service returned an error (401)" or "API key was rejected"
    Your GROQ_API_KEY in .env is missing, mistyped, or revoked. Get a fresh
    key from https://console.groq.com/keys and update .env.

"I've hit the AI service's rate limit"
    You've sent too many requests too quickly on a free tier. Wait a minute
    and try again.

--------------------------------------------------------------------------------
 24. SECURITY NOTES
--------------------------------------------------------------------------------
- Your API key lives only in .env, is loaded into memory at startup, and is
  never written to the database or log files (utils.py actively redacts
  anything that looks like a key/token/password from logs).
- .env is excluded from Git by .gitignore - never remove that line, and
  never paste your real key into a chat, issue tracker, or commit.
- JARVIS can NEVER run shell commands, arbitrary Python, or unapproved
  programs. Every action lives in a fixed, human-reviewed list in
  app/safe_actions.py, and app/command_router.py double-checks every
  argument before anything executes.
- Website addresses are validated against a strict domain pattern that
  rejects executable file extensions, embedded credentials, and non-http(s)
  schemes such as javascript: or file:.
- If you extend this project, keep this pattern: never let LLM output
  directly become a command, filename, URL, or shell argument without going
  through validation first.

--------------------------------------------------------------------------------
 25. FUTURE UPGRADE IDEAS
--------------------------------------------------------------------------------
The codebase is deliberately modular so you (or Claude, using
CLAUDE_PROMPT.txt) can safely add:
  - Weather and news lookups (new safe_actions entries calling a weather API)
  - Calendar, email, and WhatsApp integrations
  - Smart-home control
  - Computer vision / screen understanding / OCR / document analysis
  - Local LLM support via Ollama (implement a new BaseLLMProvider)
  - Retrieval-augmented generation (RAG) with a vector database
  - A plugin architecture for community-contributed safe actions
  - A dedicated offline wake-word engine (e.g. Porcupine) instead of the
    always-on speech-recognition polling used today
  - A custom JARVIS voice, global hotkeys, desktop notifications, and
    system-health monitoring/automation

Whatever you add, keep the golden rule: the AI decides WHAT to say, never
WHAT COMMAND TO RUN. Commands always come from a fixed, validated allowlist.

================================================================================
 That's it - enjoy your JARVIS assistant!
================================================================================
