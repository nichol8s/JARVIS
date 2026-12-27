# Performance Benchmarks (Verified Measurements)

Hardware: **Windows 11 · Intel Core i5 · 16 GB RAM · NVIDIA RTX 3050 Laptop GPU (4 GB VRAM) · Python 3.12.10 · Local Ollama**.

## End-to-End Live Desktop Workflows

| Workflow | Result | End-to-End Latency | Cursor Travel (`before_act=True`) | Evidence |
| --- | :---: | ---: | ---: | --- |
| Calculator `17 × 23 = 391` (zombie-frame filtered) | PASS | `4,624.0 ms` | `234–343 ms` (7/7 buttons) | `calc_fixed_demo.gif` |
| Cross-app `"write the result in Notepad"` (`391`) | PASS | `725.2 ms` | `31.0 ms` (`type_editor`) | Verified readback |
| Paint `"Open Paint and show me the Brushes menu."` | PASS | `26,208.9 ms` *(incl. cold `qwen3:4b`)* | `16–31 ms` (`Brushes`) | `paint_brushes_demo.gif` |
| Screen awareness `"Check my screen and see what am I doing."` | PASS | `2,034.2 ms` | N/A (read-only) | Grounded Paint description |
| Exact `"Jarvis, open Downloads, find the latest PDF and open it."` | PASS | `2,132.5 ms` | `234.0 ms` (`uia_invoke:verified`) | `downloads_open_pdf_demo.gif` |
| Disposable folder PDF filter (ignoring newer `.txt` & nested PDF) | PASS | `2,895.5 ms` | `250.0 ms` (`uia_invoke:verified`) | `downloads_open_pdf_demo.gif` |
| Built-in Windows 11 WinRT OCR | PASS | `638.1 ms` | N/A | Exact `'Sound Settings Test 391'` |
| Paint non-adapter Guide (generic `AutonomousAgent`) | PASS | `5,722.5 ms` | `234.0 ms` (`Brushes`) | `gen_paint_autonomous.gif` |
| Disposable Explorer Guide (generic `AutonomousAgent`) | PASS | `4,088.0 ms` | `234.0 ms` (`newest_report.pdf`) | `gen_explorer_disposable.gif` |
| Cross-app Paint → Calculator Guide | PASS | `4,749.4 ms` | `235.0 ms` (`Equals`) | `generalization_report.json` |

## Historical Model & Voice Measurements

- **Whisper `base.en` (no `initial_prompt`)**: 8/8 exact, 0/8 false reviews, `424.2 ms` median, +145 MiB RSS.
- **Vision (`qwen3.5:9b`, `960×640 JPEG q=82`)**: Cold `23.2 s` (incl. `qwen3:4b` unload, down from `41.4 s`), warm `~5.1–7.2 s`.
- **Automated Regression Suite**: **`289 passed in 42.53s`**.

*(Personal screenshots, GIFs, and raw JSON reports under `data/evidence/` are intentionally excluded from Git via `.gitignore`.)*
