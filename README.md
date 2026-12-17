# JARVIS 3.2 for Windows

This project runs a local Ollama assistant with a Qt Quick tray interface and a terminal client. Both use the same router and registered actions.

## Launch

Use PowerShell in C:\collegeproject\jarvis. If JARVIS is running already, use **Restart** in the existing tray menu to reload the project. A second copy cannot register the same global shortcut.

```powershell
.\.venv\Scripts\python.exe main.py --desktop
.\.venv\Scripts\python.exe main.py --text
.\.venv\Scripts\python.exe scripts/doctor.py
```

Run one command at a time. The desktop starts hidden. Ctrl+Space activates, Ctrl+Alt+Space opens text entry, and Escape or the activation shortcut dismisses. Voice activation leaves focus in the foreground application. Click the input or use Ctrl+Alt+Space to type. Press Enter to submit. Click the left mark for a spoken follow-up or the three dots to expand long text. Correct or retry low-confidence transcripts. A confidence score is a heuristic and can miss errors.

Use the tray for Tasks, Conversation history, Pause listening, Mute voice, Status, Settings, Restart and Exit. The shortcut check reports busy while any instance owns it. Start with Windows is opt-in and sets the JarvisDesktop3 current-user Run entry to the project pythonw.exe. Turn it off before moving the project.

## Setup on another Windows 11 laptop

Install Python 3.12, Ollama and Brave, Edge or Chrome. Start Ollama. No Playwright browser download is required.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
ollama pull qwen3:4b
.\.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('base.en',output_dir='data/models/base.en')"
```

For Accurate recognition, repeat the model command with small.en in both positions. Settings shows installed models. Extract [the Vosk US English model](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip) to data/models/vosk-model-small-en-us-0.15 for fallback and wake detection. The current workspace has all three models installed.

Copy .env.example to .env for local configuration. JARVIS_MODEL, JARVIS_HISTORY, JARVIS_PROMPT, JARVIS_BROWSER and JARVIS_DEBUG configure the backend. Only loopback Ollama is supported. Desktop overrides live in data/settings/desktop.json. Settings migrates earlier preferences on save. Changing settings resets the conversation, task context and managed browser session. Command-line mode uses the environment for its model and browser and reads saved permission settings.

## Voice and interface

Whisper runs CPU INT8 on demand, leaving VRAM for Qwen. Capture is mono 16 kHz, with pre-roll, noise threshold, silence endpoint and a 36-second safety cap. STT runs after the utterance. Microphone levels drive the listening ribbon. No microphone samples are written to disk. SAPI reads responses in plain text. Voice settings control input, output, rate and volume. Check Windows desktop microphone permission if capture fails.

Wake mode keeps a local Vosk listener open. Say Jarvis, wait for Listening, then give the command. During processing or playback use “Jarvis stop” or “Jarvis cancel” when wake mode is on. Escape remains the reliable interrupt. In-flight OS actions and already transmitted requests cannot be undone. Pause listening disables automatic capture.

The Qt scene graph renders separate click-through edges and an interactive surface on the display under the pointer. Dormant animation stops. Appearance supports dark, deep black, glass and system-derived dark material, eight presets, custom color, edge and glow intensity, motion, transparency, scale and an optional orb. The surface requests native backdrop blur on recent Windows 11 builds and falls back to translucent layers. Artwork is original.

## Agent behavior

Common compound searches are parsed locally. Less common compound action requests go to Ollama for a structured plan. Every step is validated against the registry before the first action. Model-proposed steps each require confirmation. No model-generated code, shell, selectors or coordinates run. Balanced mode permits supported low-risk direct requests. Low asks before ordinary agent actions. The review dialog offers once, task or session where permitted. Session grants apply to the displayed tool category. Sending email always requires a separate review. Use Settings → Permissions to restrict access.

Plans have a hard maximum of eight actions, a 90-second deadline checked between steps, bounded browser waits and one-minute monitoring. Blocking Windows calls can outlast a cancellation. A failed step stops its plan. Tasks shows recent statuses and action names from data/tasks.sqlite3. The audit excludes raw goals, messages, document contents and credentials. Text chat is held in memory. Rotating event logs are in data/logs.

| Example | What happens |
| --- | --- |
| Open YouTube and search Pokemon | Opens an isolated managed browser and verifies video links |
| Play the first one | Checks the current results, opens the video and checks playback |
| Pause / resume / mute / go back 10 seconds | Operates on the managed video |
| Open Brave and search Google for Python tutorials | Verifies results or asks for takeover. After completing Google's check, say Continue |
| Open Notepad and type 'Hello from JARVIS' | Requires a new empty editor and verifies the inserted text |
| How's my laptop doing? | Reads local resource counters |
| What's using memory? | Lists the largest processes |
| Watch Codex | Requests temporary read-only UI observation and stops at prompts, unexpected windows or timeout |
| What did you do? | Reads recent task outcomes |

Ordinary website launches use the configured browser or Windows default. Automation uses a separate Playwright profile with Brave first in default mode, then Edge or Chrome. Managed tabs close when the browser session ends. Websites can change, redirect or require human verification. The assistant cannot authorize another application's security prompts.

## Documents and mail

Drop one document onto the activated surface, or ask “Summarize my resume”. Discovery searches Desktop, Documents, Downloads and this project to limited depth. Ambiguous results require a numbered selection such as “Summarize 2”. Ask “Where does this document mention machine learning?” or “Compare report.pdf with proposal.pdf”. Use ‘this document’ to refer to the selected or last opened document. ‘Read this’ and ‘Summarize this’ refer to the foreground window. Supported formats include text PDFs, DOCX, CSV, XLSX, JSON, Markdown, text and common source files. The file size limit is 20 MB. Large summaries sample excerpts. Scanned PDFs need external OCR. Extracted text goes to the local provider as data.

Drafts are held in memory. Use “Draft an email to alex@example.org saying the project is complete”. Names require a private data/settings/contacts.json array such as:
```json
[{"name":"Alex Example","email":"alex@example.org"}]
```
Use your own verified contacts. No address is inferred. “Send draft” or “Email my resume to Alex” requires review before transmission. Check recipient, body and attachment path. Inbox subject search and sending require classic Outlook for Windows with a signed-in profile. Outlook acceptance does not verify delivery. No credentials are stored by the app. Gmail, calendar operations, general email management, arbitrary computer control, and automatic prompt approval are outside this implementation.

## Checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/benchmark.py
.\.venv\Scripts\python.exe scripts/benchmark.py small.en
.\.venv\Scripts\python.exe scripts/check_documents.py
```

Benchmark uses fixed SAPI samples in memory. check_documents creates a temporary two-page PDF and queries Ollama. scripts/check_desktop.py opens the real settings and performs a YouTube search from synthesized speech. scripts/smoke_desktop.py tests a native shortcut message and keyboard input. Its --launch option opens Notepad and YouTube. scripts/smoke_voice.py accesses a microphone frame and speaks a test phrase. These live checks require a Windows interactive session.

## 3.2 commands and privacy

“Open Pokémon in YouTube”, “Find Pokémon videos” and “Look up Pokémon on YouTube” use the same validated search plan. When Playwright fails, JARVIS hands a URL-encoded search to the browser and explicitly marks results unverified. Playback follow-ups need verified managed results.

Voice activation records the foreground window handle before showing the surface. The ambient window is non-activating and transparent to input. Only explicit text input requests keyboard focus. To verify on Windows, use scripts/check_focus.py and scripts/check_brave_focus.py. The latter compares Windows hit-test targets over Brave and uses Playwright for interactions within disposable tabs.

- **Where am I?** and **What tab am I on?** use the process and window title. Browser tab titles depend on what the browser exposes.
- **Read this**, **Explain this**, **Summarize this**, **Fix this** and **What's Codex doing?** use Windows accessibility information on demand. Selection takes priority over accessible visible text. Fix this offers guidance. It does not edit arbitrary files. Some custom controls, terminals and browser pages expose little or no accessible text. There is no automatic OCR.
- **Copy this** writes only a selection. **Save this** saves selected text in Downloads. **Send this to…** prepares a selection-based draft for explicit Outlook review. Reading the clipboard requires approval. Never select secrets for these operations.
- **Take a screenshot** captures the display containing the original window. **Capture active window** uses its visible rectangle, including overlapping windows. **Copy it** replaces clipboard contents. **Save it to Downloads** creates a timestamped PNG. Images expire in memory after 120 seconds by default or sooner on replacement or shutdown. Copied or saved images remain under your control. Screenshots can include private information. There is no ongoing screenshot collection.
- **Explain this screenshot** requires a separately installed local model with a reported vision capability. Text-only models receive accessible text. No screenshot is sent automatically.
- In **Screen context**, restrict screenshots, selected text, clipboard, accessibility, browser context and retention. **Agent tasks only** disables direct screen commands. Window monitoring still requires permission and remains read-only.

### Aurora and Override

Appearance contains Aurora Glass, Smoked Glass, Liquid Glass and Minimal Acrylic. Choose Arctic, Nebula, Emerald, Solar, Crimson, Monochrome or a custom palette. Glass and light adjusts motion, intensity, transparency, blur preference, grain and refraction styling. Reduced motion suppresses repeating motion.

Say “Jarvis override” or type `/override`. Expect crimson lighting and “Ready.” Ask “CPU status” for concise real counters. Disable with “Stand down”, “Normal mode” or `/override off`. The default is 15 minutes. Never, 5 minutes, 30 minutes and end of task are available. Override is transient. All permissions and confirmations still apply.

### Model evaluation

Settings → Intelligence offers Auto, Fast, Balanced, Powerful and Custom. Auto selects a measured profile per request and checks available RAM before switching models. A separate agent model takes precedence for generated plans. For an explicit screenshot explanation, leaving the vision model blank lets JARVIS inspect installed local vision capabilities and prefer a resident model. Run these from PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts/model_status.py
.\.venv\Scripts\python.exe scripts/benchmark_models.py
```

The benchmark discovers installed Ollama models. It never downloads them or executes generated actions. It measures load duration, median first visible token time, generated tokens per second including reasoning, approximate system RAM change and five exact structured answers. Warm load time is distinct from cold startup. Models need at least four correct responses to be ranked. Fast minimizes initial latency, Balanced weighs score and latency, and Powerful prioritizes score with throughput as a tiebreaker. With one qualifying model the three profiles may resolve to the same model. If none qualify, the configured model is retained. Results are stored in data/model-benchmark.json. A low-memory check defers cold runs. Close memory-heavy applications before testing larger models.

`scripts/check_context.py` verifies on-demand access in a disposable text editor. `scripts/check_aurora.py` checks normal, override and restored UI states. `scripts/check_desktop.py --variant` runs synthesized “Open Pokemon in YouTube” through Whisper, the router and managed browser.

