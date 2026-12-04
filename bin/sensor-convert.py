#!/usr/bin/env python3
"""sensor-convert.py — adapters that turn files a decision model cannot read into text or images.

Usage: python3 sensor-convert.py <path>
Output: exactly one JSON object on stdout:
  {"kind": "text", "text": "...", "note": "..."}
  {"kind": "image", "image": "<png path>", "note": "..."}          (audio: one spectrogram)
  {"kind": "image", "images": ["<png>", ...], "note": "..."}       (video: up to four frames)
  {"kind": "unsupported", "note": "..."}
Standard library only; optional extras are used when present: pypdf, pdftotext, numpy, pyarrow, ffmpeg (PATH).
Images are written to SENSOR_CONVERT_CACHE, default <agent-dir>/sensor-cache/converted.
"""
import ast
import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tarfile
import zipfile

TEXT_CAP = 40000
MEDIA_AUDIO = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
MEDIA_VIDEO = {".mp4", ".mkv", ".mov", ".webm"}


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")


def clip(text):
    return text if len(text) <= TEXT_CAP else text[:TEXT_CAP] + "\n... [clipped, %d chars total]" % len(text)


def _read(path, limit=None):
    with open(path, "rb") as f:
        return f.read() if limit is None else f.read(limit)


def _strings(data, minimum=6, limit=40):
    return [m.group().decode("ascii", "replace") for m in list(re.finditer(rb"[\x20-\x7e]{%d,}" % minimum, data))[:limit]]


# ---------------------------------------------------------------- PDF
def pdf_text(path):
    try:
        import pypdf  # optional

        reader = pypdf.PdfReader(path)
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:50])
        return text, "pypdf, %d pages" % len(reader.pages)
    except ImportError:
        pass
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=60)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", "replace"), "pdftotext -layout"
    found = _strings(_read(path, 2_000_000), 6, 200)
    return "\n".join(found), "partial: raw strings (install pypdf or pdftotext for real text)"


# ---------------------------------------------------------------- OOXML (docx / xlsx / pptx)
def _docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    paragraphs = []
    for para in xml.split("</w:p>"):
        runs = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", para, flags=re.S)
        if runs:
            paragraphs.append(html.unescape("".join(runs)))
    return "\n".join(paragraphs), "docx, %d paragraphs" % len(paragraphs)


def _xlsx_text(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            sx = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            shared = [html.unescape("".join(re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", si, flags=re.S))) for si in re.findall(r"<si>(.*?)</si>", sx, flags=re.S)]
        workbook = z.read("xl/workbook.xml").decode("utf-8", "replace") if "xl/workbook.xml" in names else ""
        sheets = re.findall(r'<sheet\s[^>]*name="([^"]*)"', workbook)
        lines = ["sheets: %s" % (", ".join(html.unescape(s) for s in sheets) or "?")]
        shown = 0
        for sheet in sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
            sx = z.read(sheet).decode("utf-8", "replace")
            rows = {}
            for attrs, inner in re.findall(r"<c\s([^>]*?)(?:/>|>(.*?)</c>)", sx, flags=re.S):
                ref = re.search(r'r="([A-Z]+)(\d+)"', attrs)
                if not ref:
                    continue
                value = re.search(r"<v>(.*?)</v>", inner or "", flags=re.S)
                if value is None:
                    value = re.search(r"<t(?:\s[^>]*)?>(.*?)</t>", inner or "", flags=re.S)
                text = html.unescape(value.group(1)) if value else ""
                if 't="s"' in attrs and text.isdigit() and int(text) < len(shared):
                    text = shared[int(text)]
                rows.setdefault(int(ref.group(2)), []).append((len(ref.group(1)), ref.group(1), text))
            for n in sorted(rows)[:200]:
                cells = ["%s=%s" % (col, text) for _, col, text in sorted(rows[n])]
                lines.append(" | ".join(cells))
                shown += 1
        return "\n".join(lines), "xlsx, sheets %d, rows shown %d" % (len(sheets), shown)


def _pptx_text(path):
    slides = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=lambda n: int(next(iter(re.findall(r"\d+", n)), 0)))
        for n in names:
            xml = z.read(n).decode("utf-8", "replace")
            texts = [html.unescape(t) for t in re.findall(r"<a:t>(.*?)</a:t>", xml, flags=re.S)]
            slides.append("## %s\n%s" % (n, "\n".join(texts)))
    return "\n".join(slides), "pptx, %d slides" % len(names)


# ---------------------------------------------------------------- notebooks, data files
def _ipynb_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        nb = json.load(f)
    out = []
    for i, cell in enumerate(nb.get("cells", [])):
        src = cell.get("source", "")
        src = "".join(src) if isinstance(src, list) else src
        out.append("# %% [%s] cell %d\n%s" % (cell.get("cell_type", "?"), i, src))
        for item in cell.get("outputs", [])[:3]:
            data = item.get("data", {})
            text = data.get("text/plain") if isinstance(data, dict) else None
            if text:
                out.append("# -> " + ("".join(text) if isinstance(text, list) else text)[:500])
    return "\n".join(out), "ipynb, %d cells" % len(nb.get("cells", []))


def _json_text(path):
    size = os.path.getsize(path)
    if size > 20_000_000:
        return _read(path, 4000).decode("utf-8", "replace"), "json, %d bytes (too large to parse; head shown)" % size
    with open(path, encoding="utf-8", errors="replace") as f:
        obj = json.load(f)
    lines = []
    if isinstance(obj, dict):
        lines.append("object with %d keys" % len(obj))
        for k, v in list(obj.items())[:40]:
            desc = type(v).__name__ + ("[%d]" % len(v) if isinstance(v, (list, dict, str)) else ("=%r" % v)[:80])
            lines.append("  %s: %s" % (k, desc))
    elif isinstance(obj, list):
        lines.append("array of %d items; first item: %s" % (len(obj), json.dumps(obj[0], ensure_ascii=False)[:400] if obj else ""))
    lines.append("--- head of the file ---")
    lines.append(_read(path, 3000).decode("utf-8", "replace"))
    return "\n".join(lines), "json, %d bytes" % size


def _delimited_text(path, delimiter):
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        sample = f.read(65536)
        f.seek(0)
        total = sum(1 for _ in f)
    rows = list(csv.reader(io.StringIO(sample), delimiter=delimiter))
    header = rows[0] if rows else []
    lines = ["%d lines, %d columns: %s" % (total, len(header), ", ".join(header))]
    for row in rows[1:21]:
        lines.append(delimiter.join(row))
    return "\n".join(lines), "delimited, delimiter %r" % delimiter


def _npy_header(stream):
    if stream.read(6) != b"\x93NUMPY":
        raise ValueError("not an .npy file")
    major, _minor = struct.unpack("BB", stream.read(2))
    if major == 1:
        hlen = struct.unpack("<H", stream.read(2))[0]
    else:
        stream.read(2)
        hlen = struct.unpack("<I", stream.read(4))[0]
    return ast.literal_eval(stream.read(hlen).decode("latin1").strip())


def _npy_text(path):
    try:
        import numpy as np  # optional

        arr = np.load(path, mmap_mode="r", allow_pickle=False)
        head = arr[:3] if arr.ndim > 1 else arr[:20]
        return "shape %s, dtype %s\nhead:\n%s" % (arr.shape, arr.dtype, head), "npy via numpy, shape %s" % (arr.shape,)
    except ImportError:
        pass
    with open(path, "rb") as f:
        header = _npy_header(f)
    return "shape %s, dtype %s, fortran_order %s" % (header.get("shape"), header.get("descr"), header.get("fortran_order")), "npy header only (numpy not installed)"


def _npz_text(path):
    lines = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            with z.open(name) as member:
                try:
                    header = _npy_header(member)
                    lines.append("%s: shape %s, dtype %s" % (name, header.get("shape"), header.get("descr")))
                except Exception as e:  # noqa: BLE001
                    lines.append("%s: %s" % (name, e))
    return "\n".join(lines), "npz, %d members" % len(lines)


def _parquet_text(path):
    try:
        import pyarrow.parquet as pq  # optional
    except ImportError:
        raise RuntimeError("parquet: pyarrow not installed")
    table = pq.read_table(path)
    lines = ["rows %d, columns %d" % (table.num_rows, table.num_columns), str(table.schema)]
    lines.append(str(table.slice(0, 5).to_pydict()))
    return "\n".join(lines), "parquet via pyarrow"


# ---------------------------------------------------------------- archives, databases, binaries
def _zip_text(path):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
    lines = ["%d entries, %d bytes uncompressed" % (len(infos), sum(i.file_size for i in infos))]
    lines += ["%s  %d B" % (i.filename, i.file_size) for i in infos[:100]]
    return "\n".join(lines), "zip, %d entries" % len(infos)


def _tar_text(path):
    with tarfile.open(path) as t:
        members = t.getmembers()[:100]
    return "\n".join(["%d members (first 100 shown)" % len(members)] + ["%s  %d B" % (m.name, m.size) for m in members]), "tar"


def _db_text(path):
    conn = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute("select name from sqlite_master where type in ('table','view') order by name")]
        lines = ["%d tables/views" % len(tables)]
        for t in tables[:50]:
            cols = [r[1] for r in conn.execute('pragma table_info("%s")' % t)]
            try:
                n = conn.execute('select count(*) from "%s"' % t).fetchone()[0]
            except sqlite3.Error as e:  # noqa: PERF203
                n = "? (%s)" % e
            lines.append("%s (%s rows): %s" % (t, n, ", ".join(cols)))
        return "\n".join(lines), "sqlite, %d tables" % len(tables)
    finally:
        conn.close()


def _bin_text(path):
    data = _read(path, 4096)
    size = os.path.getsize(path)
    hexlines = [" ".join("%02x" % b for b in data[i : i + 16]).ljust(47) + "  " + "".join(chr(b) if 32 <= b < 127 else "." for b in data[i : i + 16]) for i in range(0, min(len(data), 256), 16)]
    strings = _strings(_read(path, 1_000_000), 6, 40)
    return "%d bytes\nhex head:\n%s\nstrings:\n%s" % (size, "\n".join(hexlines), "\n".join(strings)), "binary, %d bytes" % size


def _unsupported(note):
    def adapter(_path):
        raise RuntimeError(note)

    return adapter


# ---------------------------------------------------------------- media (ffmpeg): spectrograms and frames
def cache_dir():
    return os.environ.get("SENSOR_CONVERT_CACHE") or os.path.join(os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(os.path.expanduser("~"), ".pi", "agent"), "sensor-cache", "converted")


def _fmt_duration(seconds):
    if seconds is None:
        return "unknown duration"
    seconds = int(seconds)
    return "%d:%02d:%02d" % (seconds // 3600, (seconds % 3600) // 60, seconds % 60)


def _probe(path):
    """Duration in seconds and mean volume in dB from ffmpeg's own analysis of the whole file."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found in PATH")
    proc = subprocess.run([exe, "-hide_banner", "-nostats", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, timeout=300)
    log = proc.stderr.decode("utf-8", "replace")
    m = re.search(r"Duration: ([0-9]+):([0-9]+):([0-9.]+)", log)
    duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None
    v = re.search(r"mean_volume: *(-?[0-9.]+) dB", log)
    return duration, (float(v.group(1)) if v else None)


def _png_name(path, tag):
    return os.path.join(cache_dir(), hashlib.sha256(path.encode("utf-8", "surrogatepass")).hexdigest()[:16] + "-" + tag + ".png")


def audio_image(path):
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found in PATH")
    os.makedirs(cache_dir(), exist_ok=True)
    out = _png_name(path, "spectrum")
    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-lavfi", "showspectrumpic=s=1600x512:legend=1:scale=log", out], check=True, timeout=300)
    duration, mean = _probe(path)
    return {"kind": "image", "image": out, "note": "audio spectrogram (log scale), %s, mean volume %s" % (_fmt_duration(duration), ("%s dB" % mean) if mean is not None else "unknown")}


def video_images(path):
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found in PATH")
    os.makedirs(cache_dir(), exist_ok=True)
    duration, mean = _probe(path)
    if not duration:
        raise RuntimeError("could not read the video duration")
    frames = []
    for i, fraction in enumerate((0.1, 0.35, 0.6, 0.85)):
        out = _png_name(path, "frame%d" % (i + 1))
        subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.2f" % (duration * fraction), "-i", path, "-frames:v", "1", "-vf", "scale=800:-1", out], check=True, timeout=300)
        frames.append(out)
    return {"kind": "image", "images": frames, "note": "video %s, 4 frames at 10/35/60/85%%, mean volume %s" % (_fmt_duration(duration), ("%s dB" % mean) if mean is not None else "unknown")}


ADAPTERS = {
    ".pdf": pdf_text, ".docx": _docx_text, ".xlsx": _xlsx_text, ".pptx": _pptx_text,
    ".ipynb": _ipynb_text, ".json": _json_text, ".csv": lambda p: _delimited_text(p, ","), ".tsv": lambda p: _delimited_text(p, "\t"),
    ".npy": _npy_text, ".npz": _npz_text, ".parquet": _parquet_text,
    ".zip": _zip_text, ".tar": _tar_text, ".gz": _unsupported("gz: compressed stream, decompress first"), ".tgz": _unsupported("tgz: compressed stream"),
    ".db": _db_text, ".sqlite": _db_text, ".sqlite3": _db_text,
    ".bin": _bin_text, ".dat": _bin_text, ".adc": _bin_text, ".cf32": _bin_text, ".iq": _bin_text,
    ".7z": _unsupported("7z: no standard-library reader"),
    ".pt": _unsupported("pt: pickled torch object, not inspected"), ".pth": _unsupported("pth: pickled torch object, not inspected"),
    ".pkl": _unsupported("pkl: pickle, not inspected for safety"), ".safetensors": _unsupported("safetensors: tensor container, not inspected here"),
    ".gguf": _unsupported("gguf: model container, not inspected here"), ".exe": _unsupported("exe: executable"), ".dll": _unsupported("dll: executable"),
}


def main(argv):
    if len(argv) != 2:
        emit({"kind": "unsupported", "note": "usage: sensor-convert.py <path>"})
        return 1
    path = argv[1]
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in MEDIA_AUDIO:
            emit(audio_image(path))
            return 0
        if ext in MEDIA_VIDEO:
            emit(video_images(path))
            return 0
        adapter = ADAPTERS.get(ext)
        if adapter is None:
            emit({"kind": "unsupported", "note": "no adapter for %s files" % (ext or "extensionless")})
            return 0
        text, note = adapter(path)
    except Exception as e:  # noqa: BLE001
        emit({"kind": "unsupported", "note": "%s adapter failed: %s: %s" % (ext, e.__class__.__name__, e)})
        return 0
    if not text or not text.strip():
        emit({"kind": "unsupported", "note": "%s: adapter produced no text (%s)" % (ext, note)})
        return 0
    emit({"kind": "text", "text": clip(text), "note": note})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
