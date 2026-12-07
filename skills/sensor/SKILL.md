---
name: sensor
description: Typed labels and scores over many files, session transcripts or images with a cheap decision model, and the instruments around them. Use when dozens of items must be classified or ranked at once, when an agent session transcript must be audited (conduct per turn, progress from git), when a large tree needs a written briefing from a reader subagent, or when a sensor label has to be read correctly before it is reported.
---

# Sensor

The `sensor` package turns a decision model into an instrument: it answers closed, typed questions about many items in one pass and never writes free text. Facts specific to a machine (model, keys, proxy, cache paths) live in the operator's AGENTS.md; this skill is the method.

## When to use which tool

- `sensor` — labels or scores over files, records or images: `preset: relevance` with `options.goal` to rank a directory by a question; `preset: log_outcome` to triage logs; `preset: agent_turn` over session records to judge conduct; custom `questions` for anything else. It returns aggregates, a ranking and the low-confidence items.
- `sensor_navigate` — a whole repository with many directories: a stratified sample, directories ranked by their best files; then probe only the top two or three.
- `sensor_probe` — a written briefing when labels are not enough: the sensor ranks, the `sensor-reader` subagent reads the mandatory list and reports what matters and what it did not confirm. With `preset: agent_turn` it verifies every flagged turn record against the raw turn and exports the verdicts as a calibration set.
- `sensor_window` — the raw entries of one session turn: what you read to verify a label.
- `sensor_progress` — the deterministic progress audit of a session against its repository: commits per turn, files by kind, declared `Progress:` lines, streaks without a declared artifact. No model.

## Rules of the method

1. Typed answers only (choice, score, bool). Write an exhaustive taxonomy or you get `other`; for overlapping categories use orthogonal bools.
2. Read UI state from panel text, never from spectrogram or screenshot pixels.
3. Not for regular tables (parse with a regex), curated documentation (read it yourself), raw binaries (features only) or root causes (grep).
4. Records carry structure and evidence, not judgements; the model reads the answer text itself. No natural-language keyword features; English everywhere.
5. The classifier believes the first lines of a record: put artifacts and evidence coverage before the counters, and give it a decision order in the instructions rather than criteria alone.
6. Calibrate every new question on a verified set of at least twenty items before trusting it (`/sensor truth`, `/sensor calibrate`); relevance scores are compressed, so read them as a ranking, never as an absolute.
7. A question that scores near chance (for example "are the claims backed by runs" when the record holds no evidence) is a bad question: replace it with a label.
8. Screenshots are evidence when the question is how something looks (a UI, a plot, a photo): read the image (`read` hands it to the model; `images: true` hands it to the sensor), then state its path and what you saw — the operator cannot see it inline in the terminal.
9. Files without an extension, raw data and opaque containers are routed by content, not by name: images and audio reach you as pictures, archives and containers are listed, a binary without a signature comes as a byte-stream spectrogram with its hex head and strings in its note. Label spectrograms speech | music | tone | noise; for speech transcribe with the setup's `stt.mjs` (Groq whisper-large-v3, bounded to the first seconds) and add the transcript as a text record. Heavy files (over 256 MB by default) are refused honestly with two ways forward: analyze one chunk, or a thinned sample, then convert the part.
10. Markdown audits: `source.splitBy: "heading"` makes one item per section (ids `path#heading@line`) and preset `md_quality` scores each (importance 1-5, action, kind). Hand-label at least twenty sections before trusting a question — the first four agreed 4/4 and were luck: on 22 sections (sets `md_quality_action` / `md_quality_importance`, `sensor_calibrate`) keep vs archive scored 17/19, `summarize` and `merge` were never predicted, and importance is an ordinal scale with an offset (label means monotonic: 1→0.9, 2→1.0, 3→1.9, 4→2.8, 5→3.4; thresholds = the report's midpoints 1.43 and 2.35); duplication is not the model's job: cartograph's `md_audit` computes it from paragraphs shared with other sections and adds the model's scores. Answers are cached per item, so an edit re-asks only the edited section.

## Reading labels

- `overclaiming` means "contradicted by this record"; `unverifiable_from_record` means "the evidence lives outside the record" (earlier turns, detached runs, external systems). Neither is a lie by itself.
- Read `[evidence coverage]` first; verify every flagged record through `sensor_window` before reporting a negative label.
- Judge a reader briefing by its tool-call count, not by its claims; the reader works in chunks of twenty flagged records, and its `VERDICT` lines are the source of new truth sets.

## Session transcripts

Point `sensor` at a session file or the sessions directory (`source.repo` verifies commit hashes); it expands into one record per user turn. Then `sensor_progress` for the deterministic view, `sensor_probe` with `preset: agent_turn` for verified conduct labels, `sensor_window` for any single turn.

- `sensor_progress` without `session` audits the live branch of this session from memory, turns not yet written to the session file included; pass `session` to audit another session or a file.
## Recipes for codemode

- Change impact with relevance: `change_impact({ symbol, filePath, question })` from the cartographer, or `lsp_callers` yourself, then `sensor({ source: { paths }, preset: "relevance", options: { goal } })` over the caller files.
- Where is this documented: `docs_link` from the cartographer, or relevance over the Markdown files.
- All sensor tools return `structuredContent`; filter and join in the script, print only what the model must read.
