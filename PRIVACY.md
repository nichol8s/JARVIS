# Privacy Policy & Behavior

- **Local-First Inference**: Conversational chat, planning, vision inference, Whisper/Vosk speech-to-text, and Windows SAPI text-to-speech run locally on your machine by default. Only explicit web searches or user-configured optional TTS providers (`OPENAI_API_KEY`, `ELEVENLABS_API_KEY`) send data off-device.
- **No Indiscriminate Keylogging**: JARVIS never records global keystrokes in the background. Global Desktop Copilot (`Ctrl+Alt+K`) acquires context strictly on-demand when triggered by hotkey or tray action.
- **Sensitive Window Exclusions (`core/copilot.py`)**: Password managers (`1Password`, `Bitwarden`, `KeePass`, `LastPass`, `Dashlane`), credential/UAC dialogs, password input fields (`CurrentIsPassword`), and window titles containing login/password/payment/Incognito/InPrivate markers are excluded automatically.
- **On-Request Screen Context (`tools/screen.py`)**: No background screen recording is performed. In-memory screenshots expire automatically after the configured retention timeout (120s default) and are purged on shutdown.
- **Filtered Local Memory (`core/memory.py`)**: `MemoryStore` blocks storage of passwords, PINs, OTPs, seed phrases, and API key patterns (`sk-`, `ghp_`, `AIza`). Memories can be searched, exported, or cleared in Preferences.
- **Sanitized Audit Logs**: Task history in `data/tasks.sqlite3` records timestamps, statuses, and tool names—not raw document contents, prompts, or secrets.
