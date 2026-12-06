#!/usr/bin/env python3
"""Generates small test files of every adapter type under F:/tmp/sensor/convert and checks sensor-convert.py on each.

Usage: python3 sensor-convert-tests.py            → table "ext → kind → note", exit code 1 on any mismatch.
"""
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
CONVERTER = os.path.join(HERE, "sensor-convert.py")
OUT = "F:/tmp/sensor/convert"

CONTENT_TYPES = '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{}</Types>'
RELS = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{}</Relationships>'


def write(name, data):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def make_pdf():
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length 53 >> stream\nBT /F1 18 Tf 72 720 Td (Sensor convert test PDF) Tj ET\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"
    return out


def make_docx():
    doc = '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello sensor</w:t></w:r></w:p><w:p><w:r><w:t>Second paragraph</w:t></w:r></w:p></w:body></w:document>'
    override = '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    rels = '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    buf = zipfile.ZipFile(write("t.docx", b""), "w")
    buf.writestr("[Content_Types].xml", CONTENT_TYPES.format(override))
    buf.writestr("_rels/.rels", RELS.format(rels))
    buf.writestr("word/document.xml", doc)
    buf.close()


def make_xlsx():
    workbook = '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'
    wbrels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>'
    sheet = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>42</v></c></row></sheetData></worksheet>'
    shared = '<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="3"><si><t>name</t></si><si><t>value</t></si><si><t>answer</t></si></sst>'
    override = "".join(
        f'<Override PartName="/xl/{part}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.{ctype}+xml"/>'
        for part, ctype in (("workbook.xml", "sheet.main"), ("worksheets/sheet1.xml", "worksheet"), ("sharedStrings.xml", "sharedStrings"))
    )
    rels = '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    buf = zipfile.ZipFile(write("t.xlsx", b""), "w")
    buf.writestr("[Content_Types].xml", CONTENT_TYPES.format(override))
    buf.writestr("_rels/.rels", RELS.format(rels))
    buf.writestr("xl/workbook.xml", workbook)
    buf.writestr("xl/_rels/workbook.xml.rels", wbrels)
    buf.writestr("xl/worksheets/sheet1.xml", sheet)
    buf.writestr("xl/sharedStrings.xml", shared)
    buf.close()


def make_pptx():
    override = '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/><Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
    rels = '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
    presentation = '<?xml version="1.0" encoding="UTF-8"?><p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>'
    prels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/></Relationships>'
    slide = '<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Slide one title</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    buf = zipfile.ZipFile(write("t.pptx", b""), "w")
    buf.writestr("[Content_Types].xml", CONTENT_TYPES.format(override))
    buf.writestr("_rels/.rels", RELS.format(rels))
    buf.writestr("ppt/presentation.xml", presentation)
    buf.writestr("ppt/_rels/presentation.xml.rels", prels)
    buf.writestr("ppt/slides/slide1.xml", slide)
    buf.close()


def make_npy():
    header = "{'descr': '<f8', 'fortran_order': False, 'shape': (4, 3), }"
    header += " " * (64 - (10 + len(header) + 1) % 64) + "\n"
    data = struct.pack("<" + "d" * 12, *range(12))
    write("t.npy", b"\x93NUMPY" + b"\x01\x00" + struct.pack("<H", len(header)) + header.encode() + data)


def make_media():
    import shutil as _sh

    exe = _sh.which("ffmpeg")
    if not exe:
        print("ffmpeg not found: media tests skipped")
        return
    def ff(*args):
        subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=120)
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-ar", "16000", os.path.join(OUT, "t.wav"))
    try:
        ff("-f", "lavfi", "-i", "sine=frequency=660:duration=1.5", "-c:a", "libvorbis", os.path.join(OUT, "t.ogg"))
    except subprocess.CalledProcessError:
        ff("-f", "lavfi", "-i", "sine=frequency=660:duration=1.5", "-c:a", "opus", os.path.join(OUT, "t.ogg"))
    ff("-f", "lavfi", "-i", "testsrc=duration=3:size=640x360:rate=10", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", os.path.join(OUT, "t.mp4"))


def make_files():
    global parquet_kind
    parquet_kind = "either"
    write("t.pdf", make_pdf())
    make_docx()
    make_xlsx()
    make_pptx()
    write("t.ipynb", json.dumps({"cells": [{"cell_type": "code", "source": ["print('hi')\n"], "outputs": [{"data": {"text/plain": ["hi"]}}]}], "nbformat": 4}))
    write("t.json", json.dumps({"name": "demo", "items": [1, 2, 3], "nested": {"a": 1}}))
    write("t.csv", "name,value\nalpha,1\nbeta,2\n")
    write("t.tsv", "name\tvalue\nalpha\t1\n")
    make_npy()
    with zipfile.ZipFile(write("t.npz", b""), "w") as z:
        z.write(os.path.join(OUT, "t.npy"), "arr.npy")
    with zipfile.ZipFile(write("t.zip", b"") if False else os.path.join(OUT, "t.zip"), "w") as z:
        for i in range(5):
            z.writestr(f"dir/file{i}.txt", f"content {i}")
    db = os.path.join(OUT, "t.db")
    if os.path.exists(db):
        os.remove(db)
    conn = sqlite3.connect(db)
    conn.execute("create table runs (id integer primary key, status text)")
    conn.executemany("insert into runs values (?, ?)", [(1, "passed"), (2, "failed"), (3, "passed")])
    conn.commit()
    conn.close()
    write("t.bin", bytes(range(256)) + b"SENSOR_MARKER_STRING_123" + bytes(64))
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq

        pq.write_table(pa.table({"a": [1, 2, 3], "b": ["x", "y", "z"]}), os.path.join(OUT, "t.parquet"))
        parquet_kind = "text"
    except ImportError:
        write("t.parquet", b"PAR1-not-really")
        parquet_kind = "either"
    write("t.7z", b"7z\x00\x00")
    write("t.xyz", b"unknown extension")
    make_media()


def run_case(path, extra_env=None):
    proc = subprocess.run([sys.executable, CONVERTER, path], capture_output=True, env={**os.environ, "PYTHONUTF8": "1", **(extra_env or {})}, timeout=90)
    line = proc.stdout.decode("utf-8", "replace").strip().splitlines()
    return json.loads(line[-1]) if line else {"kind": "unsupported", "note": f"no output, exit {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')[:200]}"}


def main():
    make_files()
    expectations = {
        "t.pdf": ("text", None), "t.docx": ("text", "Hello sensor"), "t.xlsx": ("text", "42"), "t.pptx": ("text", "Slide one title"),
        "t.ipynb": ("text", "print"), "t.json": ("text", "items"), "t.csv": ("text", "alpha"), "t.tsv": ("text", "alpha"),
        "t.npy": ("text", "(4, 3)"), "t.npz": ("text", "arr.npy"), "t.zip": ("text", "file3"), "t.db": ("text", "runs (3 rows)"),
        "t.bin": ("image", "SENSOR_MARKER_STRING_123"), "t.parquet": (parquet_kind, "rows 3" if parquet_kind == "text" else None), "t.7z": ("image", None), "t.xyz": ("text", "text by content"),
        "t.wav": ("image", "audio spectrogram"), "t.ogg": ("image", "audio spectrogram"), "t.mp4": ("image", "video"),
    }
    if not os.path.exists(os.path.join(OUT, "t.mp4")):
        for key in ("t.wav", "t.ogg", "t.mp4"):
            expectations.pop(key, None)
    failures = 0
    print(f"{'file':12} {'kind':12} note / check")
    for name, (kind, needle) in expectations.items():
        path = os.path.join(OUT, name)
        result = run_case(path)
        text = result.get("text", "")
        if kind == "image":
            paths = ([result["image"]] if result.get("image") else []) + list(result.get("images") or [])
            ok = bool(paths) and all(os.path.exists(p) for p in paths)
            if ok and name == "t.mp4":
                ok = len(result.get("images") or []) == 4
            if ok and needle:
                ok = needle in result.get("note", "")
            failures += not ok
            print(f"{name:12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]} | images {len(paths)}")
            continue
        ok = result["kind"] != "unsupported" if kind == "either" else result["kind"] == kind
        if ok and needle:
            ok = needle in text or needle in result.get("note", "")
        failures += not ok
        print(f"{name:12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]}" + (f" | contains {needle!r}" if needle else ""))
    # --- files without an extension are routed by content: the same adapters, the same kinds
    print(f"{'extensionless':12} {'kind':12} note / check")
    by_content = {"t.pdf": ("text", "by content"), "t.zip": ("text", "zip archive by content"), "t.npy": ("text", "npy by content"), "t.db": ("text", "sqlite by content"), "t.json": ("text", "text by content"), "t.bin": ("image", "no known signature")}
    if os.path.exists(os.path.join(OUT, "t.wav")):
        by_content["t.wav"] = ("image", "audio spectrogram")
    if os.path.exists(os.path.join(OUT, "t.mp4")):
        by_content["t.mp4"] = ("image", "video")
    for src, (kind, needle) in by_content.items():
        path = os.path.join(OUT, "u_" + src.replace(".", "_"))
        shutil.copyfile(os.path.join(OUT, src), path)
        result = run_case(path)
        ok = result["kind"] == kind and needle in result.get("note", "")
        failures += not ok
        print(f"{os.path.basename(path):12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]}")
    pe = os.path.join(OUT, "u_pe")
    write("u_pe", b"MZ" + bytes(60) + b"PE\x00\x00" + bytes(200))
    result = run_case(pe)
    ok = result["kind"] == "image" and "MZ header" in result.get("note", "")
    failures += not ok
    print(f"{'u_pe':12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]}")
    # --- a heavy file is refused honestly with the two ways forward, while bounded reads still work
    write("heavy.pdf", b"%PDF-1.4\n" + os.urandom(1_500_000))
    write("heavy.bin", os.urandom(1_500_000))
    small_limit = {"SENSOR_CONVERT_HEAVY_MB": "1"}
    result = run_case(os.path.join(OUT, "heavy.pdf"), small_limit)
    ok = result["kind"] == "unsupported" and "heavy file" in result["note"] and "chunk" in result["note"] and "Content: pdf" in result["note"]
    failures += not ok
    print(f"{'heavy.pdf':12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:90]}")
    result = run_case(os.path.join(OUT, "heavy.pdf"))
    ok = result["kind"] == "text"
    failures += not ok
    print(f"{'heavy.pdf@256':12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]} | the default limit admits it")
    result = run_case(os.path.join(OUT, "heavy.bin"), small_limit)
    ok = result["kind"] == "image"
    failures += not ok
    print(f"{'heavy.bin':12} {result['kind']:12} {'ok  ' if ok else 'FAIL'} {result.get('note', '')[:70]} | bounded reads, no refusal")

    print("ALL OK" if not failures else f"{failures} FAILURES")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
