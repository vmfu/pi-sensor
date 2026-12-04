# Changelog

## 0.1.0 - 2026-12-04

- `sensor`: typed questions over many files in one call; 8 texts per request; content-hash cache; head+tail, full or code-aware sampling; images; `source.exclude` and `source.include`; content-key dedupe; adapters for files the model cannot read (pdf, docx, xlsx, pptx, ipynb, json/csv, npy/npz/parquet, zip/tar, SQLite, binaries; audio to spectrograms and video to frames via ffmpeg) with a conversion cache.
- `sensor_navigate`: stratified sample of a tree, directories ranked by their best files.
- `sensor_probe`: deterministic round 1 plus the shipped `sensor-reader` subagent (mandatory reading list, honest `read` / `not read` lists), or a reader-driven Akinator loop with automated round 2 over the `other` bucket.
- `sensor_timeline`: period-by-label tables straight from the tool.
- Commands: `/sensor probe`, `/sensor stats`, `/sensor calibrate`, `/sensor truth`, `/sensor sample`, `/sensor clear`, `/sensor models`.
