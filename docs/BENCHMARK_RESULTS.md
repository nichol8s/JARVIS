# Local benchmark results

Run from the repository root in PowerShell. Use an idle Ollama server. The matrix releases its own test models. The workflow creates two uniquely named Desktop PDFs and may leave the final model warm until expiry. It uses fresh histories except for existing-answer export, suppresses memory retrieval for privacy and does not benchmark speech. Physical volume changes are outside the automated workflow.

    .\.venv\Scripts\python.exe -m pytest -q -ra
    .\.venv\Scripts\python.exe -m scripts.benchmark_matrix
    .\.venv\Scripts\python.exe -m scripts.benchmark_workflow
    .\.venv\Scripts\python.exe -m scripts.benchmark_voice
    .\.venv\Scripts\python.exe scripts/smoke_desktop.py

## Isolated provider comparison

Temperature zero, thinking disabled, 96-token ceiling, identical schema and prompt. Each group begins without a resident model, then repeats twice with the same context. Disk caches may differ. Checks are Tokyo, cba from a reversed string, and open_application for Calculator. No predicted action is executed. Units are milliseconds except tokens/second and MiB. Complete local JSON is in data/matrix-1798358091953945900.json.

|Model|Context|Cold total|Warm totals|Warm median|Warm worst|Failures|Checks passed|Warm tok/s|Ollama VRAM MiB|
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
|qwen3:4b|4096|8637.67|817.25, 799.34|808.30|817.25|0|9/9|35.71|2236|
|qwen3:8b|4096|14540.3|2067.88, 1999.4|2033.64|2067.88|0|9/9|13.59|2201|
|qwen3.5:9b|4096|18151.53|2974.46, 2927.88|2951.17|2974.46|0|9/9|11.18|1616|
|qwen3:4b|2048|8619.21|736.2, 728.04|732.12|736.2|0|9/9|40.25|2222|
|qwen3:8b|2048|13797.61|1868.48, 1865.24|1866.86|1868.48|0|9/9|14.82|2216|
|qwen3.5:9b|2048|18654.47|3161.24, 2970.39|3065.81|3161.24|0|9/9|10.76|1599|
|qwen3:4b|8192|8748.0|970.74, 975.39|973.07|975.39|0|9/9|29.41|2196|
|qwen3:8b|8192|13638.52|1975.18, 1956.67|1965.93|1975.18|0|9/9|14.03|2243|
|qwen3.5:9b|8192|18266.96|2973.06, 2963.69|2968.38|2973.06|0|9/9|11.16|1630|

The first attempt in data/matrix-1798358001502317000.json had six wrong action labels on 4B and 8B with abbreviated action descriptions, despite correct capital and string checks. It stopped on a residency query timeout after 8B cleanup. The revised run used explicit action descriptions for all models and bounded retry on the status query. The two sets are not interchangeable. No general tool-selection accuracy follows from a single synthetic task.

## Backend workflow

The unchanged short prompt failed to produce useful content twice at the guard times described in the audit. The table shows optimized data/workflow-1798358289744398200.json. First useful means a nonblank answer chunk received by the assistant consumer. Counts include any appended path. A file reference can add words. Timings are milliseconds.

|Case|Model|State|First useful|Total|Words|Chunks|Model calls|Result|
|---|---|---|---:|---:|---:|---:|---:|---|
|short|qwen3:4b|cold|9635.7|9668.1|51|1|1|completed|
|short|qwen3:4b|warm|1944.38|1944.85|51|1|1|completed|
|short|qwen3:4b|warm|1969.92|1970.48|51|1|1|completed|
|capital|qwen3:4b|warm|577.35|577.76|1|1|1|completed|
|network|qwen3:4b|warm|1627.22|1627.85|32|1|1|completed|
|python|qwen3:4b|warm|3257.33|3257.95|66|1|1|completed|
|date|qwen3:4b|warm|653.37|653.8|2|1|1|completed|
|medium|qwen3:8b|cold|14981.55|31578.46|188|218|1|completed|
|export|—|—|438.8|439.47|4|1|0|completed|
|combined|qwen3:8b|warm|451.15|101171.3|952|1203|1|completed|
|long|qwen3:8b|warm|380.04|95042.65|904|1145|1|completed|

Warm short 4B median 1957.67 ms, worst 1970.48 ms, zero execution failures. The 50-word question yielded only 32 words. Tokyo and May 12 were correct. The 4B Python reply overgeneralized slicing to iterables. The final router sends that question to SMART. A subsequent warm 8B test correctly described sequences, with 670.52 ms first text and 23293.56 ms total. A warm SMART repeat of the RAM prompt began at 511.15 ms and finished at 3986.47 ms. It gave two accurate sentences. SMART reused residency and answered the next capital question in 670.14 ms following cancellation. A stop scheduled one second into generation returned at 1016.87 ms from submission. This includes scheduling overhead.

The 250-word request covered all four topics in 188 words. The standalone long answer included all four monitored terms in 904 words. The combined answer had attention, embeddings and output, but the exact substring token was absent. The combined request did not enumerate the standalone prompt's required sections. The one-page export and three-page combined PDF reopened with extractable content. No full factual or visual grading was performed. After staged publication was added, a warm two-sentence combined retest produced a readable 1967-byte PDF in 4263.89 ms with one model call, first text 428.94 ms. Long timings predate this staging change.

## Direct and desktop checks

Without any provider stream calls, time returned in 56.7 ms, CPU in 216.18 ms, Calculator in 67.04 ms, Notepad in 106.98 ms and Downloads in 584.46 ms. Both application processes and the Explorer location were observed. Managed YouTube search verified the query and visible results in 9831.98 ms. Separate live volume and mute changes were deliberately omitted. A native PySide6 run measured three UI acknowledgement events at 5.60, 4.77 and 3.82 ms. It expanded at 307 characters, stopped with 339 preserved, and then completed a CPU request in 241.65 ms. Automated desktop testing isolated playback in memory. It did not modify the saved mute preference.

## Synthetic speech

Offline SAPI memory stream. Samples in order are Calculator twice, Notepad, Downloads, a two-sentence RAM explanation and the YouTube query. Each sample is routed without executing a tool. The RAM prompt is scored by transcription. Vosk decodes during frame processing. Its finalization time alone excludes this work. No real microphone, room, or playback timing is included. Original case-sensitive comparisons produced five mismatches despite matching normalized transcripts. The rerun normalizes both sides before parsing. See data/voice-comparison.json and data/voice-normalized.json.

|Engine|Cold total|Warm totals ms|Warm median|Warm worst|Exact normalized|Matched|Needs review|
|---|---:|---|---:|---:|---:|---:|---:|
|Vosk|1067.55|655.76, 599.89, 661.9, 699.84, 931.97|661.9|931.97|6/6|6/6|0|
|base.en|1109.19|525.59, 591.29, 497.0, 486.48, 577.96|525.59|591.29|6/6|6/6|0|
|small.en|2544.1|1661.81, 1640.87, 1707.65, 1752.37, 1723.13|1707.65|1752.37|6/6|6/6|3|
