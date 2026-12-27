# Rollback on this checkout

No preference migration or global configuration change is required. To restore just the previous text model, choose qwen3.5:9b in Normal / Balanced and apply. Leave context at 4096 and endpoint silence at 720 ms. The saved preference file was not edited by this pass.

This checkout already had uncommitted work. A reset or wholesale restore from HEAD would lose it. Before replacing anything, stop JARVIS after pending tasks complete and save any later work separately. Review each changed file against its pre-pass copy under data/pre-latency-pass. That ignored local directory contains the source files touched by this pass, including earlier uncommitted edits. It is not a backup of the entire repository.

For example, compare the routing file with **git diff --no-index -- data/pre-latency-pass/providers/models.py providers/models.py**. After checking for later edits, restore the required pre-pass files as a consistent set by copying them to their matching relative locations. For a single reviewed file the PowerShell command is **Copy-Item -LiteralPath data/pre-latency-pass/providers/models.py -Destination providers/models.py**. Use a merge for files edited since this pass.

New files in this pass are providers/resources.py, scripts/benchmark_matrix.py, scripts/benchmark_workflow.py, tests/test_latency_pass.py and the five docs files. Move them aside only when rolling back the matching source changes. Preserve earlier untracked modules such as providers/lifecycle.py, providers/speech_queue.py and core/metrics.py. Rerun **.\.venv\Scripts\python.exe -m pytest -q**. The pre-pass suite had 186 tests. Generated reports and uniquely named test PDFs can remain separate from the source rollback.

## Freefall Integration Rollback

To disable the Freefall integration without reverting code, uncheck **Settings → Agents → Enable Freefall compatible adapter** (or set `"freefall_enabled": false` in `data/settings/desktop.json`).

New files added by the Freefall integration:
- `providers/freefall.py`
- `core/desktop_agent.py`
- `tools/highlight.py`
- `tests/test_freefall_integration.py`
- `docs/FREEFALL_INTEGRATION.md`
- `docs/FREEFALL_BENCHMARKS.md`

Modified files: `core/agent.py`, `providers/models.py`, `providers/speech.py`, `providers/speech_queue.py`, `tools/screen.py`, `ui/voice.py`, `ui/preferences.py`, `ui/Capsule.qml`, `ui/desktop.py`, `README.md`, `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md`, and `docs/ROLLBACK.md`. Use `git diff <file>` before reverting any individual file to preserve earlier uncommitted work.
