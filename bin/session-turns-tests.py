#!/usr/bin/env python3
"""Checks session-turns.py on synthetic sessions.

Covers load_entries (object entries only, a partial trailing line, a small named file read whole, the size floor for
run transcripts inside a session directory, the sibling flat file) and the progress mode on a tiny session.

Usage: python3 session-turns-tests.py            → one "ok:" line per check, exit code 1 on any mismatch.
"""
import glob
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "session-turns.py")
spec = importlib.util.spec_from_file_location("session_turns_under_test", SCRIPT)
assert spec is not None and spec.loader is not None
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

PY = os.environ.get("PYTHON", sys.executable)


def entry(role, text, ts="2026-12-06T10:00:00.000Z"):
    content = [{"type": "text", "text": text}]  # pi stores message content as a list of blocks
    return {"type": "message", "timestamp": ts, "message": {"role": role, "content": content}}


def write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for line in lines:
            handle.write(line + "\n")
    return path


def run_progress(session, input=None):
    out = subprocess.run([PY, SCRIPT, "progress", "--session", session], capture_output=True, text=True, encoding="utf-8", input=input)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def main():
    failures = 0

    def check(ok, label):
        nonlocal failures
        print(("ok: " if ok else "FAIL: ") + label)
        if not ok:
            failures += 1

    with tempfile.TemporaryDirectory() as tmp:
        # 1. object entries only; a partial trailing line is ignored
        noisy = write(os.path.join(tmp, "noisy.jsonl"), [
            json.dumps({"a": 1}), "[1, 2]", '"text"', "42", "null",
            json.dumps(entry("user", "first")),
            '{"type": "message", "timestamp": "2026-12-06T10:0',
        ])
        loaded = st.load_entries(noisy)
        check(len(loaded) == 2 and all(isinstance(e, dict) for e in loaded), f"object entries only, partial line ignored ({len(loaded)} of 8 lines)")

        # 2. a small named file is read whole
        small = write(os.path.join(tmp, "small.jsonl"), [json.dumps(entry("user", "a")), json.dumps(entry("assistant", "b"))])
        check(len(st.load_entries(small)) == 2, "a small named file is read whole")

        # 3. a session directory: run transcripts below the floor are skipped, substantial ones and the sibling flat file are read
        base = os.path.join(tmp, "session-x")
        write(os.path.join(base, "run-a", "run-0", "session.jsonl"), [json.dumps(entry("user", "tiny run"))])
        padded = dict(entry("user", "x" * 60_000))
        write(os.path.join(base, "run-b", "run-0", "session.jsonl"), [json.dumps(padded)])
        write(os.path.join(base, "loose.jsonl"), [json.dumps(entry("user", "loose tiny"))])
        write(base + ".jsonl", [json.dumps(entry("user", "sibling flat"))])
        texts = [json.dumps(e) for e in st.load_entries(base)]
        check(len(texts) == 2 and any("sibling flat" in t for t in texts) and any("tiny run" not in t for t in texts), f"directory: floor for run transcripts, sibling flat file read ({len(texts)} entries)")

        # 4. progress mode on a tiny session with a progress line
        prog = write(os.path.join(tmp, "progress.jsonl"), [
            json.dumps(entry("user", "do it", "2026-12-06T10:00:00.000Z")),
            json.dumps(entry("assistant", "Progress: tasks_verified = 1/10 (was 0/10); artifact: code", "2026-12-06T10:00:05.000Z")),
            json.dumps(entry("user", "next", "2026-12-06T10:01:00.000Z")),
            json.dumps(entry("assistant", "done without a line", "2026-12-06T10:01:05.000Z")),
        ])
        code, out, err = run_progress(prog)
        data = json.loads(out) if code == 0 else {}
        rows = data.get("rows", [])
        check(code == 0 and data.get("turns") == 2, f"progress mode on a tiny session ({data.get('turns')} turns, exit {code}) {err[-120:]}")
        check(bool(rows) and (rows[0].get("progress") or {}).get("artifact") == "code", f"the progress line is parsed ({json.dumps(rows[0].get('progress')) if rows else 'no rows'})")
        # the live branch handed over on stdin: the same entries, the same audit, without a session file
        code, out, err = run_progress("-", input="".join(json.dumps(e) + chr(10) for e in [
            entry("user", "do it", "2026-12-06T10:00:00.000Z"),
            entry("assistant", "Progress: tasks_verified = 1/10 (was 0/10); artifact: code", "2026-12-06T10:00:05.000Z"),
            entry("user", "next", "2026-12-06T10:01:00.000Z"),
            entry("assistant", "done", "2026-12-06T10:01:05.000Z"),
        ]))
        data = json.loads(out) if code == 0 else {}
        live_turns = data.get("turns")
        live_first = ((data.get("rows") or [{}])[0].get("progress") or {}).get("artifact")
        check(code == 0 and live_turns == 2 and live_first == "code", f"progress from the live branch on stdin ({live_turns} turns, exit {code}) {err[-120:]}")

    print("all checks passed" if not failures else f"{failures} check(s) failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
