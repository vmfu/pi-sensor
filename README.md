# pi-sensor

Decision models as a sensor for [pi](https://pi.dev) coding-agent sessions: typed labels, scores and yes/no answers over hundreds of files in one call, for a few cents of nothing — the free Perplexity decider on OpenRouter does the reading.

## What it gives you

- **`sensor`** — one typed question set over many files at once. Text is sampled head+tail (or a code-aware excerpt), packed 8 texts per call, cached by content hash; images are read as images; files the model cannot read (pdf, docx, xlsx, ipynb, parquet, archives, SQLite, binaries) are converted by the bundled `bin/sensor-convert.py`, audio and video by ffmpeg into spectrograms and frames. Returns aggregates, the `other` bucket, low-confidence items and a ranking — never free text. Presets: `log_outcome`, `relevance`.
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
