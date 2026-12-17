# Roadmap

## Completed in Current Phase
- Stabilized full-response preservation across `Thinking`, `Speaking`, `Success`, speech interruption, and rapid follow-up queries.
- Eliminated `setMask` clipping during long compact responses and replaced native white Qt Quick `ScrollBar` chrome with dark-glass custom scrollbar + RichText code/table rendering.
- Added Global Desktop Copilot (`Ctrl+Alt+K`), Writing Assistant, Coding Copilot + Terminal Intelligence, Safe Diff-Approved Patching with rollback, Local SQLite Memory (`data/memory.sqlite3`), and Authenticated Loopback VS Code Extension Bridge.

## Next Priorities
1. **Inline Ghost-Text Pilot**: Add dedicated VS Code inline completion provider using `EditorBridge` without intercepting OS-wide `Tab`/`Enter` keys.
2. **Multi-Language Polish**: Run native human evaluations for Hindi and Malayalam translations and add customizable glossary rules in `WritingAssistant`.
3. **Live Microphone & Premium Voice Calibration**: Complete live human voice endpointing benchmarks (`720 ms` vs `850 ms`) and verify OpenAI / ElevenLabs streaming when API credentials are supplied.
4. **Calendar & OAuth Email Workflows**: Extend `tools/mail.py` with OAuth mail/calendar providers while preserving confirmation gates.
5. **Supervised Coding Agent Workflows**: Build supervised approval/escalation workflows for development tasks using diff previews and test verification.
