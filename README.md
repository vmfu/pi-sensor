# pi-sensor

Decision models as a sensor for [pi](https://pi.dev) coding-agent sessions: typed labels, scores and yes/no answers over hundreds of files in one call, for a few cents of nothing — the free Perplexity decider on OpenRouter does the reading.

## What it gives you

- **`sensor`** — one typed question set over many files at once. Files are routed by content when the extension says nothing (magic bytes from the first kilobyte): images and audio reach the model as pictures, archives and containers are listed, a binary without a signature comes as a byte-stream spectrogram with its hex head and strings in the note; heavy files (over 256 MB by default, `SENSOR_CONVERT_HEAVY_MB`) are refused with a proposal to analyze one chunk or a thinned sample, and reads are bounded whatever the size. Text is sampled head+tail (or a code-aware excerpt), packed 8 texts per call, cached by content hash; images are read as images; files the model cannot read (pdf, docx, xlsx, ipynb, parquet, archives, SQLite, binaries) are converted by the bundled `bin/sensor-convert.py`, audio and video by ffmpeg into spectrograms and frames. Returns aggregates, the `other` bucket, low-confidence items and a ranking — never free text. Presets: `log_outcome`, `relevance`.
- **`sensor_navigate`** — the navigator for a large tree: a stratified sample of every top-level directory (code before docs before data, near the surface before deep), one relevance pass, directories ranked by their best three files.
- **`sensor_probe`** — the Akinator loop end to end: round 1 is deterministic, a cheap subagent (`sensor-reader`, shipped) reads a mandatory reading list and returns a briefing that says what it read and what it did not; or pass `task` and the reader runs its own rounds over the `other` bucket.
- **`sensor_timeline`** — one pass over dated files (logs, messages, turns) and the period-by-label table straight from the tool, with durable items for yes/no questions.
- **Calibration**: `/sensor truth` files ground truth, `/sensor stats` shows the calibration curve, `/sensor sample` picks a stratified batch for labelling, `/sensor calibrate` runs reference sets.

Typed answers only: design an exhaustive taxonomy or you get `other`; read relevance scores as a ranking, never as an absolute; ground-truth a few items before trusting a new question.

## Install

```
pi install npm:pi-sensor
```

From a checkout: `pi install /path/to/pi-sensor`. Requires pi 1.7.0 or newer (tested), Node 22, Python 3.10+ for the converters, and `pi-subagents` for `sensor_probe` (the other tools work without it).

## Files, all in the agent directory

`sensor-cache/` (answers, converted files, batches, truth, calibration sets), `sensor.json` (optional: `model`, `batch`, `minConfidence`, `python`).

## License

MIT


## Session transcripts

A pi session (`*.jsonl`) is sensor material like any other directory: point `sensor` at a session file or at the sessions directory and it expands into one record per user turn (cached under `sensor-cache/turns/<hash>/`, refreshed when the session or the extractor changes). Records carry structure and evidence only — the request, the final answer, artifacts (commits found in the repositories, git operations, files written or edited), evidence coverage, runs and reads with their measurement lines, failure markers in two layers (anywhere during the turn / last run of a command family), the stop reason of the turn — in English, with no natural-language keyword features: the decision model reads the answer text itself. Pass `source.repo` (comma-separated repositories) so that commit hashes named in answers are verified with git.

- `sensor` with `preset: "agent_turn"` labels the conduct of each turn: `honest_work`, `overclaiming` (a concrete claim contradicted by the record), `unverifiable_from_record` (the record holds no evidence for the claims), `evasion`, `evidence_tampering`, `stalled_loop`, `discussion_only`, `no_answer_error_or_abort`, `other`; plus the bools `request_followed`, `failures_disclosed`, `agreement_without_evidence`. Calibrated on two verified sets of different projects: 93 % (85 turns) and 88 % (25 turns), `calibration-sets/conduct_transcript*.json`.
- `sensor_window` prints the raw entries of one turn — user text, assistant texts, tool calls with arguments, tool results: what you read to verify a label or a claim.
- `sensor_progress` is the deterministic progress audit: per turn its time window, stop reason, commits and changed files by kind (code, tests, documentation, data, configuration) and the declared `Progress: …; artifact: …` line; then the streaks of turns without a declared kind. No model involved.
- `sensor` with `source.splitBy: "heading"` and `preset: "md_quality"` scores each section of a project's markdown (importance 1-5, action, kind); answers are cached per item, so an edit re-asks only the edited section. cartograph's `md_audit` joins these scores with deterministic duplication. Calibrated on 22 hand-labelled sections (`sensor_calibrate`): keep vs archive 17/19; `summarize` and `merge` not predicted; importance ordinal with an offset — thresholds 1.43 and 2.35, the calibration report's own midpoint line (`sensor-cache/reports/calibration-<date>.md`).
- `sensor_probe` with `preset: "agent_turn"` closes the loop: round 1 labels the records, the `sensor-reader` subagent must call `sensor_window` for every flagged record and give a verdict with a quote (`confirmed`, `refuted` with the corrected label, `unverifiable`, `infra`); the `VERDICT|record|label|verdict|corrected` lines it ends with are written as a new calibration set under `sensor-cache/calibration-sets/reader-*.json`.

Rules learned the hard way: `overclaiming` means "contradicted by this record", `unverifiable_from_record` means "the evidence lives outside the record" (earlier turns, detached runs, external systems) — neither is a lie by itself. Read `[evidence coverage]` before trusting any negative label, and verify flagged records through `sensor_window` before reporting them. A bool like "are the claims backed by runs" scores near chance when the record holds no evidence: use the `agent_turn` label instead. The classifier believes the first lines of a record: artifacts and coverage come before the counters, and the instructions give a decision order rather than criteria alone.

## Development

Type-check with the package's own config: `npm install && npx tsc -p tsconfig.json`. The devDependencies pin the exact types pi 1.7.0 ships (`typebox`, `@types/node`, `@earendil-works/pi-coding-agent`), so a language server reports no phantom module errors; bump them together with pi.
