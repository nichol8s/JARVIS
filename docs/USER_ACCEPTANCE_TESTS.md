# JARVIS User Acceptance Tests & Visual Evidence

Executed against the real **Aurora Glass** PySide6 application (`ui.desktop.Desktop`) on Windows 11 (`Intel Core i5`, `16 GB RAM`, `RTX 3050 4 GB VRAM`, `quality="base.en"`).

## Root Causes of Previously Reported Personal Failures

| Failure | Root Cause | Fix Verified |
| --- | --- | --- |
| **A.** Guide Mode returned Qwen3 8B text instead of highlighting Equals | Foreground window was browser/IDE instead of Calculator; narrow phrase regex | `_resolve_guide_window()` finds real Calculator window, matches Equals synonyms, glides `AICursorOverlay` + `HighlightOverlay`, returns concise `'Here is the equals button.'` (`404 ms`) |
| **B.** `"The plan is empty or exceeds the step limit."` | Natural paraphrases fell through to LLM planner returning `[]` / malformed JSON / `<think>` blocks; raw `Registry.validate()` error surfaced | Deterministic routes added for common paraphrases; `<think>` & markdown fences stripped; actionable errors for empty/malformed/oversized plans |
| **C.** Notepad `"Could not isolate one visible Notepad editor."` | Windows 11 tabbed Notepad initializes asynchronously and can contain multiple child inputs | `find_notepad_editor()` retries up to `3.0 s`, prefers `RichEditD2DPT` under `NotepadTextBox`, excludes search/toolbar fields, handles multi-tab UIA `Document` fallback |
| **D.** Unreliable Calculator workflow | Natural phrasing (`"multiply 17 into 23"`, `"point to the equal button"`) missed deterministic skills | Added Indian-English `"into"` operator, natural math/guide paraphrases, and UWP focus-settle waits |
| **E.** Unreliable contextual grounding (`391`) | Tool outputs weren't reliably persisted/queried before LLM/screen fallback | Structured `TaskContext` records verified `Calculator` results; `"What was the result?"` returns `'391.'` directly in **`57 ms`** (zero LLM, zero webpage text) |
| **F.** Overly verbose answers | Generic `DEFAULT_PROMPT` allowed multi-paragraph replies to simple facts | Updated `DEFAULT_PROMPT` for calm 1–2 sentence replies unless detail requested (`"Who is the father of the nation?"` → `'Mohandas Karamchand Gandhi.'`) |
| **G.** Poor Aurora Glass readability | `#171c26` base with `0.78–0.92` container opacity let bright pages bleed through | Deepened obsidian glass base (`#0d111a`), raised opacity ordering (`Liquid 0.90 < Aurora 0.94 < Smoked 0.96`), raised container opacity to `0.94+` |

## Live Acceptance Results (Actual Aurora Glass App)

| # | Request | Status | Latency | Actual Output / Evidence |
| --- | --- | :---: | ---: | --- |
| 1 | `Hello, JARVIS.` | **Pass** | `518.1 ms` | `'Hello. How can I help?'` |
| 2 | `Open Calculator.` | **Pass** | `351.3 ms` | `'Calculator window verified.'`, `CURSOR_VIS=True` ([01_calculator_cursor.png](file:///C:/collegeproject/jarvis/data/evidence/01_calculator_cursor.png)) |
| 3 | `Show me where the equals button is.` | **Pass** | `404.5 ms` | `'Here is the equals button.'`, `EQUALS_HIGHLIGHT=True`, `AI_CURSOR=True` ([02_equals_guide_cursor.png](file:///C:/collegeproject/jarvis/data/evidence/02_equals_guide_cursor.png)) |
| 4 | `Point to the equal button.` | **Pass** | `476.3 ms` | `'Here is the equals button.'` |
| 5 | `Multiply 17 by 23.` | **Pass** | `569.1 ms` | `'Calculator shows 391.'` |
| 6 | `What was the result?` | **Pass** | `57.5 ms` | `'391.'` (verified `TaskContext`, zero LLM) |
| 7 | `Clear Calculator.` | **Pass** | `953.0 ms` | `"Invoked Clear. Calculator's display or navigation items changed."` |
| 8 | `Open Notepad and type Hello, my name is Nikhil.` | **Pass** | `420.7 ms` | Verified readback `'Hello, my name is Nikhil'` on fresh empty tab ([03_notepad_verified.png](file:///C:/collegeproject/jarvis/data/evidence/03_notepad_verified.png)); refuses non-empty restored tab safely |
| 9 | `Open Downloads.` | **Pass** | `127.1 ms` | `'Opened C:\\Users\\nikhi\\Downloads.'` |
| 10 | `Who is the father of the nation?` | **Pass** | `1,475.8 ms` | `'Mohandas Karamchand Gandhi.'` ([04_aurora_readability.png](file:///C:/collegeproject/jarvis/data/evidence/04_aurora_readability.png)) |
| 11 | `Switch to Preview Mode.` | **Pass** | `51.6 ms` | `'Switched desktop interaction mode to PREVIEW.'` |
| 12 | `Cancel plan` | **Pass** | `55.6 ms` | `'Pending desktop plan cancelled.'` |
| 13 | `Switch to Guide Mode.` | **Pass** | `56.6 ms` | `'Switched desktop interaction mode to GUIDE.'` |
| 14 | Persisted Whisper preference | **Pass** | — | `PERSISTED_QUALITY=base.en`, backup saved at `data/settings/desktop.json.bak` |
| 15 | Wrong-window protection | **Pass** | — | Verified live earlier (`ApplicationFrameHost -> Notepad` aborted, len `0`) |
| 16 | Controlled browser (title, scroll, error) | **Pass** | `1,092.2 ms` | Verified earlier via installed Chromium + Playwright (`scrollY 0→600→0`) |
| 17 | Transformers + PDF artifact | **Pass** | `22.3 s` | Verified earlier (`1` page, `437` chars, contains `"attention"`) |
| 18 | Live microphone (Indian English) | **Not Tested** | — | Requires human voice (see [VOICE_PERFORMANCE.md](VOICE_PERFORMANCE.md)) |
| 19 | Acoustic speaker output / barge-in | **Not Tested** | — | Requires human listening |

## Visual Computer-Use & GIF Evidence (Arrival-Synced Cursor)

- [calc_visual_demo.gif](file:///C:/collegeproject/jarvis/data/evidence/calc_visual_demo.gif) — All 7 Calculator buttons (`Clear → 1 → 7 → × → 2 → 3 → =`), `before_act=True`, `ok=True`, **`2.78 s`**, 18 frames (`Calculator shows 391.`)
- [explorer_downloads_demo.gif](file:///C:/collegeproject/jarvis/data/evidence/explorer_downloads_demo.gif) — File Explorer visible sidebar `Downloads` click, `before_act=True`, `ok=True`, **`5.31 s`**, 36 frames
- [settings_display_demo.gif](file:///C:/collegeproject/jarvis/data/evidence/settings_display_demo.gif) — Windows Settings `Display` navigation, **`1.35 s`**, 8 frames
- Automated suite: **`247 passed in 8.77s`** (including strict `cursor_arrived_ts <= action_ts` ordering & Pause/Resume/Cancel tests)

## Visual Evidence Files

- [01_calculator_cursor.png](file:///C:/collegeproject/jarvis/data/evidence/01_calculator_cursor.png) — Independent luminous cyan AI cursor with dark obsidian `JARVIS · Calculator` pill
- [02_equals_guide_cursor.png](file:///C:/collegeproject/jarvis/data/evidence/02_equals_guide_cursor.png) — AI cursor with motion trail + scan arc + glowing `Equals` button highlight
- [03_notepad_verified.png](file:///C:/collegeproject/jarvis/data/evidence/03_notepad_verified.png) — Modern tabbed Windows 11 Notepad with verified `Hello, my name is Nikhil`
- [04_aurora_readability.png](file:///C:/collegeproject/jarvis/data/evidence/04_aurora_readability.png) — High-contrast obsidian Aurora Glass pill over pure white background
