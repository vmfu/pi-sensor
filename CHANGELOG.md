# Changelog

## 0.4.6 - 2026-12-08

- `sensor_progress` `kinds`: the description the first-sentence cut of the prompt diet broke on the dot of `e.g.` (`... from the plan header, e.g`) restored: `e.g. 'code,tests'`.

## 0.4.5 - 2026-12-08

Prompt diet: the sensor skill's description to one sentence.

## 0.4.4 - 2026-12-08

Prompt diet, duplicate rules: every `promptGuidelines` bullet that repeated a section or the work system removed (one rule, one home) — the sensor section keeps the method and gains the sensor_progress cadence (every few turns of a goal run and before completion); the `<rules>` section of the prompt shrank by about 2 300 chars across packages.

## 0.4.3 - 2026-12-08

- `sensor_ask` (exposure `codemode`, namespace `sensor`): the sensor engine with a custom question set — the direct `sensor` tool carries presets only and no longer declares the question schema (3 156 → about 1 300 chars). The source and options schemas are module constants shared by both tools; nothing looks up the registry at registration (a first version did and broke the extension's load — caught by the tool-choice regression and the SDK smoke). 20 assertions in `test/split.test.mjs`.

## 0.4.2 - 2026-12-08

Prompt diet (fixed per-request overhead of the harness, measured by pi-setup scripts/prompt-size.mjs): tool descriptions to two sentences; parameter description strings to their first sentence (schemas untouched); `sensor_window`, `sensor_timeline` and `sensor_calibrate` are `exposure: "codemode"` under the namespace `sensor` — callable from codemode scripts, listed by codemode, not declared to the model (the model was declared 34 tools, 29 889 chars; after the diet across packages 22 tools, 18 340 chars). Tool-choice regression 10/10 before and after.

## 0.4.1 - 2026-12-07

- `sensor_calibrate` tool: the calibration sets as a tool (per-label accuracy, misses with the model's answer, mean score per label and, when the label means are monotonic, the midpoints between adjacent labels as thresholds); sets may use `splitBy: heading` with section ids in `id` (matched by file and line when a heading differs in invisible characters); the set's paths are de-duplicated and the item cap raised (a set that lists one file many times was cut at 500).
- Preset `md_quality` reworded to criteria decidable from the text alone: records of finished work are archive, open items / tables / rules / references / explanations are keep; importance asks for durability. Calibrated on 22 hand-labelled sections: keep vs archive 17/19, `summarize` and `merge` not predicted, importance ordinal with an offset (label means 0.9 / 1.0 / 1.9 / 2.8 / 3.4; thresholds as the report prints them: 1.43 and 2.35; an earlier text of this entry said 1.4 and 2.3, a truncation).

## 0.4.0 - 2026-12-07

- `source.splitBy: "heading"`: Markdown files become one item per section (ATX headings; ids `path#heading@line`, lines pointing into the original file); the cache key carries the section text.
- Preset `md_quality`: importance (1-5), action (keep | summarize | merge | archive | unsure), kind (requirement | decision | howto | status | changelog | todo | discussion | other) for the sections of a project's markdown; cartograph's `md_audit` joins it with deterministic duplication.
- Cache is per item instead of per batch: an edit re-asks only the items whose text changed; `calls` counts live model calls.
- `test/split.test.mjs`: 17 assertions through a fake registry (splitter, ids, states, cache sensitivity).

## 0.3.2 - 2026-12-07

- `sensor-convert.py` routes by content when the extension says nothing: magic bytes from the first kilobyte send images and audio to the model as pictures, list archives and containers, decompress compressed streams for the first 8 MB and read what is inside, and turn a binary without a signature (raw IQ, executables, unknown data) into a byte-stream spectrogram whose note carries the hex head, byte statistics and strings.
- Heavy-file policy: whole-file adapters (PDF, OOXML, parquet, tables, video) refuse files over `SENSOR_CONVERT_HEAVY_MB` (default 256) with the content name and two ways forward — one chunk or a thinned sample; long recordings are spectrogrammed for their first 60 s and say so; durations come from the container headers; binary pictures read only the head and sparse windows.
- `sensor_probe` passes the target to the reader together with a free-form task (the reader does not see the tool arguments).
- Skill rule 9: content routing, speech | music | tone | noise for spectrograms, transcription through the setup's `stt.mjs`, the heavy-file rule.
- Conversion cache: a refusal (`unsupported`) is never cached, and the cache key carries the converter's mtime — a newer converter takes effect at once instead of replaying old refusals (found live: 12 stale "no adapter for extensionless files" answers survived the upgrade).
- Tests: extensionless copies route to the same adapters, a fake PE is recognised, a heavy PDF is refused with the proposals while a heavy binary still gets its picture.
## 0.3.1 - 2026-12-07

- `sensor_progress` without `session` audits the live branch of the session from memory (entries handed to the extractor on stdin), so turns not yet written to the session file are audited too.
- `session-turns.py`: `load_entries` keeps object entries only (a line that parses into a list or a scalar no longer breaks `split_turns`), reads a named session file whole however small, and applies the 50 KB floor only to run transcripts inside a session directory (branched sessions: `*/run-*/*.jsonl`, plus the sibling flat file). `bin/session-turns-tests.py` checks this on synthetic sessions.
- `sensor_progress`, `sensor_window`: an extractor failure shows the end of the traceback (the exception line) instead of its head.
## 0.3.0 - 2026-12-07

- The method ships with the package: the `sensor` skill (`skills/sensor/SKILL.md`: rules, presets, reading labels, transcripts, calibration, codemode recipes) and an always-on prompt section `sensor` registered in `before_agent_start`, so the operator's AGENTS.md keeps machine facts only.
- Progress lines accept ratios in the value (`10/16`); reader-set record names are resolved by the tail (timestamp and turn), whatever prefix the reader copied.

## 0.2.0 - 2026-12-07

- Session transcripts as sensor material: `sensor` expands pi session `*.jsonl` files into one record per user turn (`bin/session-turns.py extract`, cached by session and extractor identity; `source.repo` verifies commit hashes against repositories); `sensor_window` prints the raw turn; `sensor_progress` audits progress deterministically from git and declared `Progress:` lines.
- Presets `agent_turn` (conduct per turn, calibrated 93 %/88 % on two verified sets) and `progress` (artifact kind by file type).
- Structured results: `sensor`, `sensor_window` and `sensor_progress` declare `outputSchema`, so codemode scripts receive structures (summary, ranking, rows, text) instead of text.
- `sensor_probe` with `preset: agent_turn`: round 1 labels the turn records, the reader verifies every flagged record through `sensor_window` with a quote, and the `VERDICT` lines become a calibration set (`sensor-cache/calibration-sets/reader-*.json`).
- Probe round 2 carries a ready-made sensor call over the other list; the briefing starts with the number of sensor calls; briefing language follows the goal text (`language: auto|ru|en`).

## 0.1.0 - 2026-12-04

- `sensor`: typed questions over many files in one call; 8 texts per request; content-hash cache; head+tail, full or code-aware sampling; images; `source.exclude` and `source.include`; content-key dedupe; adapters for files the model cannot read (pdf, docx, xlsx, pptx, ipynb, json/csv, npy/npz/parquet, zip/tar, SQLite, binaries; audio to spectrograms and video to frames via ffmpeg) with a conversion cache.
- `sensor_navigate`: stratified sample of a tree, directories ranked by their best files.
- `sensor_probe`: deterministic round 1 plus the shipped `sensor-reader` subagent (mandatory reading list, honest `read` / `not read` lists), or a reader-driven Akinator loop with automated round 2 over the `other` bucket.
- `sensor_timeline`: period-by-label tables straight from the tool.
- Commands: `/sensor probe`, `/sensor stats`, `/sensor calibrate`, `/sensor truth`, `/sensor sample`, `/sensor clear`, `/sensor models`.
