# Real-Time Architecture

JARVIS runs a single coordinated, event-driven pipeline inside the existing PySide6 / Aurora Glass application — no duplicate microphones, TTS queues, Ollama managers, or desktop agents.

## Core Modules

- **`core/realtime.py`** — Single `RealtimeHub` instance wired into `ui/desktop.py`:
  - `ConversationSession`: Continuous follow-up window (`live_conversation=True`, `conversation_timeout_s=25`) so users can ask follow-ups without repeating `"Jarvis"`.
  - `SentenceChunker`: Incremental sentence-aware splitter for streaming TTS with `<think>` stripping, JSON/tool-call suppression, and duplicate-sentence filtering.
  - `LiveScreenWatcher`: **Opt-in** (`live_screen_awareness=False` by default) lightweight foreground-window watcher (`poll_ms=500`). Performs **zero** screenshots or GPU inference while idle.
  - `ProactiveMonitor`: **Opt-in** (`proactive_assistance=False` by default) cooldown-gated (`45 s`) watcher for visible error window titles; never clicks, types, or modifies files.
  - `frame_digest()` / `should_analyze_frame()`: Fast 16×16 grayscale BLAKE2b digest to skip OCR/vision on unchanged frames.
  - `cancel_all()` / `shutdown()`: Unified cancellation triggered by Aurora Glass Stop and `Ctrl+Alt+Escape` emergency stop.
- **`core/computer_use.py`** — `DesktopObserver`, `VisualCursorCoordinator` (real Qt `arrival_event` sync), `StepTrace`, and `invoke_uia_control()` (with `Invoke`, `Select`, and `LegacyIAccessible.DoDefaultAction` fallback).
- **`core/autonomous_loop.py`** — Bounded `Observe → Understand → Plan → Locate → Move AI Cursor → Await Arrival → Revalidate → Act → Pulse → Verify → Reobserve` loop using validated JSON action primitives and `qwen3:4b` structured output (`think=False`, `temperature=0`).
- **`core/desktop_agent.py`** — `TaskContext` cross-app verified memory (`last_verified_result`, `last_app_name`, `previous_app_name`, `last_selected_file`, `completed_actions`, 600 s expiry), `GUIDE`/`PREVIEW`/`ACTION` modes, and confirmation tickets.

## Hardware-Safe Concurrency

- One `lifecycle.lock` serializes Whisper and Ollama VRAM/RAM usage on `RTX 3050 (4 GB VRAM)` + `16 GB RAM`.
- All blocking UIA, OCR, inference, and automation run off the Qt main thread and communicate via Qt `Signal`s.
- Default profile keeps `qwen3:4b` for structured planning/fast responses, `qwen3:8b` for general reasoning, `qwen3.5:9b` for vision only when required, and manual `OVERDRIVE` for `inkling-2-mini:q2_k`.
