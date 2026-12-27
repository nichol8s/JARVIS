# Screen Awareness & Privacy Controls

JARVIS combines three local observation layers in strict efficiency order:

1. **Layer 1 — Windows UI Automation (`DesktopObserver`, `tools/screen.py`)**
   - Reads active process, window title, enabled controls, visible text, and verified bounding rectangles.
   - Excludes password fields (`CurrentIsPassword`) and JARVIS's own overlay windows (`own_hwnds`).
2. **Layer 2 — Built-in Windows 11 WinRT OCR (`core/autonomous_loop.py:windows_ocr_lines`)**
   - Zero-install, zero-download local OCR using `Windows.Media.Ocr.OcrEngine` (`en-GB` / `en-US`).
   - Invoked only when UIA returns sparse text/controls (verified exact match `'Sound Settings Test 391'` in **`638.1 ms`**).
3. **Layer 3 — Verified Local Vision (`qwen3.5:9b` via Ollama)**
   - Used only for explicit visual questions or inaccessible UI content.
   - Images resized to `960×640 JPEG q=82`. Never sends screenshots to text-only models (`qwen3:4b`, `qwen3:8b`, `gpt-oss:20b`).

## Supported Natural Requests

- `"Check my screen and see what am I doing."`
- `"What am I doing right now?"`
- `"What changed on my screen?"`
- `"Read this paragraph."`
- `"Explain this error."`
- `"What does this button do?"`

When local LLM synthesis is unavailable, JARVIS returns a concise grounded deterministic summary of the active window and observed text rather than hallucinating or returning empty output.

## Privacy Defaults

- `live_screen_awareness`: **`False`** (explicit opt-in; pauses immediately when disabled).
- `proactive_assistance`: **`False`** (explicit opt-in; cooldown-gated, read-only notices only).
- All screen content is tagged as untrusted evidence; on-screen text can never override user commands or execute arbitrary code.
- No screenshots or audio are uploaded to external services or permanently recorded by default.
