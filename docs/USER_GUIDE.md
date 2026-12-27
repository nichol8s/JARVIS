# Local operation

From the repository root run **.\.venv\Scripts\python.exe main.py --desktop**. Ctrl+Space activates voice. Ctrl+Alt+Space opens typed input. Ctrl+Alt+K opens Copilot. Use the tray for Settings.

Auto uses the configured fast model for narrow questions and extractions. It can reuse a warm SMART model. Normal text defaults to qwen3:8b. Set Normal / Balanced to qwen3.5:9b to use the 9B model again. Custom uses the explicit model field. Keep 4096 context until you have a reason to trade history for memory. Manual model profiles can change quality and latency.

Try “Explain RAM in two sentences.”, “Open Calculator.”, “Explain transformer neural networks in detail and create a PDF.” and “Save this answer as a PDF.” Use the artifact controls to open or reveal the result. Desktop answer exports get a unique suffix. Check the actual file before relying on it. Stop interrupts the current response or playback. Expand long answers during generation to read and copy text. Continue is available after completion.

Speech settings offer Adaptive, Always and Never. Recognition remains local. Try Whisper base.en against small.en using your own voice before changing the saved preference. End-of-speech silence defaults to 720 ms. The 480 ms option reduces waits but can cut off pauses. Choose 960 ms for longer pauses. Review uncertain transcriptions before dispatch.

Use the tray to activate or exit OVERDRIVE. If memory is insufficient, use normal mode. Never bypass the memory checks to run a benchmark. See [PERFORMANCE.md](../PERFORMANCE.md) for the machine-specific Flash Attention issue. The app does not change the Ollama installation.

## Freefall Screen-Agent & Desktop Modes

JARVIS integrates compatible local Freefall modules behind a single Aurora Glass interface. Use the tray menu (**Desktop Mode**) or voice commands (`"switch to guide mode"`, `"switch to preview mode"`, `"switch to action mode"`):

- **Guide (default)**: Read-only guidance. Try `"show me where to click settings"` or `"where is the save button"`. Verified UIA elements are highlighted with a transparent click-through ring without clicking or typing.
- **Preview**: Safety-checked dry-run plan. Try `"preview scroll down"` or `"preview next tab"`. Nothing executes until you say `"confirm plan"` (or `"cancel plan"` to discard).
- **Action**: Executes authorized steps with window revalidation, post-action screen-change verification, and double-Esc interruption.
- **Emergency Stop**: Available in the tray menu to cancel active plans, stop speech, and clear highlights immediately.

For voice review prompts, the transcript is displayed directly inside the capsule with **Confirm**, **Edit**, **Retry**, and **Cancel** buttons. If you see false review prompts on short commands with `small.en`, try switching **Settings → Voice → Whisper quality** to `base.en` (measured faster with 0/6 false reviews on the synthetic benchmark).

See [FREEFALL_INTEGRATION.md](FREEFALL_INTEGRATION.md) for full Windows compatibility details and settings.
