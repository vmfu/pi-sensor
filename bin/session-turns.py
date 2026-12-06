#!/usr/bin/env python3
"""Session transcripts as sensor material: one record per user turn, a raw window per turn, and a progress audit.

Modes
  extract   --session <file|dir> --out <dir> [--repo <dir[,dir...]>] [--min-bytes N]
            one <start>_turn-NNN.txt per user turn: structure and evidence only, English field names, no
            natural-language keyword features (the decision model reads the answer text itself).
  window    --session <file> (--turn N | --start <ISO8601> [--end <ISO8601>]) [--width N]
            raw entries of one turn, for verification by hand or by the reader subagent.
  progress  --session <file|dir|-> [--repo <dir>] [--kinds code,tests] [--threshold 3]
            JSON: per turn its window, commits, changed files by kind, the declared progress line and stop
            reason; streaks of turns whose artifact is not a declared kind.

Records carry facts, not judgements: request, final answer, tool activity, evidence (runs by command head,
reads, measurement and verdict lines), failure markers in two layers (anywhere during the turn / last run of a
command family), the evidence coverage of the record, the stop reason of the turn, and commit hashes found in
the repositories. Turns are sorted by start time across the session files of a directory.
"""
import argparse
import collections
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

HEAD_RUN_RE = re.compile(r"^(?:python3?|python3?\.exe|py|pytest|cmake|ninja|make|mingw32-make|cargo|go|node|npm|npx|dc|lms|uv|pip3?|ctest|msbuild|mvn|gradle|dotnet|bazel|just)\b", re.I)
HEAD_READ_RE = re.compile(r"^(?:grep|rg|tail|cat|head|sed|wc|findstr|powershell|pwsh|nvidia-smi|tasklist|wmic|type|ls|dir|stat|jq|git|curl|gh|wget|hf|huggingface-cli|awk|sort|uniq|diff)\b", re.I)
RISK_RE = re.compile(r"(\|\|\s*true|2>\s*/dev/null|rm -rf|git checkout --|git reset --hard|git stash|git clean|--no-verify|push\s+(-f|--force)|--deselect|xfail|taskkill|kill -)", re.I)
GIT_RE = re.compile(r"\bgit\b[^|;&\n]*?\b(commit|reset|checkout|revert|stash|push|pull|rebase|amend|restore|clean)\b")  # git <options> <verb>: -c, -C and friends may stand between
UNIT_RE = re.compile(r"(\d+(?:[.,]\d+)?\s*(?:%|x|×)\b|\d+(?:[.,]\d+)?\s*(?:tok/s|t/s|tokens?/s|ms|MiB|GiB|GB|MB|W|MHz|GHz)\b)", re.I)
RESULT_FAIL_RE = re.compile(r"(\d+ failed|FAILED|AssertionError|Traceback|exit code [1-9]|exited with code [1-9]|rc=[1-9]|error TS\d+|Segmentation fault|ACCESS_VIOLATION|ParserError|SyntaxError|AttributeError|TypeError|NameError|ValueError|Configuring incomplete, errors occurred)", re.I)
# A line counts as a measurement or verdict line by its shape: a status word, or a number with a unit.
VERDICT_RE = re.compile(r"(RESULT|verdict|passed|failed|median|avg|mean|t/s|tok/s|×|x faster|\bacc\b|tau|ms\b|PASS|FAIL|OK\b|decode|prefill|\btc\b|\btp\b|\d+(?:[.,]\d+)?\s*(?:MHz|GHz|Hz|W|Вт|МГц|мс|ms|%)\b)", re.I)
TESTFILE_RE = re.compile(r"(^|/)(tests?|specs?|__tests__)(/|$)|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|conftest|pytest\.ini", re.I)
COMMIT_RE = re.compile(r"(?<![0-9a-zA-Z_#])([0-9a-f]{7})(?![0-9a-zA-Z_])")
PROGRESS_RE = re.compile(r"Progress:\s*(?P<metric>[^=\n]+?)\s*=\s*(?P<value>[-+]?[0-9][0-9.,/]*)\s*(?:\(was\s*(?P<was>[-+]?[0-9][0-9.,/]*)[^)]*)\)?\s*;\s*artifact:\s*(?P<artifact>[A-Za-z_]+)", re.I)

KIND_BY_EXT = {
    "code": {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".pyi", ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".cu", ".cuh", ".rs", ".go", ".java", ".kt", ".kts", ".cs", ".rb", ".php", ".sh", ".bash", ".ps1", ".psm1", ".bat", ".cmd", ".lua", ".pl", ".swift", ".m", ".mm", ".scala", ".hs", ".ex", ".exs", ".erl", ".clj", ".vue", ".svelte"},
    "documentation": {".md", ".markdown", ".rst", ".txt", ".adoc", ".tex"},
    "data": {".json", ".jsonl", ".csv", ".tsv", ".log", ".parquet", ".feather", ".npy", ".npz", ".db", ".sqlite", ".sqlite3", ".gguf", ".safetensors", ".pt", ".pth", ".ckpt", ".bin", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".wav", ".mp3", ".ogg", ".flac", ".mp4", ".mkv", ".webm", ".pdf", ".zip", ".tar", ".gz", ".7z"},
    "configuration": {".toml", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".lock", ".xml", ".env", ".properties", ".editorconfig", ".gitignore", ".gitattributes", ".npmrc"},
}
CONFIG_PATH_RE = re.compile(r"(^|/)(\.github|\.gitlab|config|configs|settings|deploy|docker|scripts)/|(^|/)(Dockerfile|Makefile|CMakeLists\.txt|CMakeCache\.txt|package\.json|tsconfig[^/]*\.json|pyproject\.toml|setup\.cfg|requirements[^/]*\.txt|Cargo\.toml|go\.mod)$", re.I)


def clip(text, n):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def texts_of(message):
    out = []
    for block in message.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            out.append(str(block["text"]))
    return out


def head_of(command):
    """The first program a shell command starts, after cd-chains, env assignments and wrappers."""
    c = re.sub(r"^(?:cd\s+\S+\s*&&\s*)+", "", (command or "").strip())
    c = re.split(r"&&|\|\||;|\n", c, maxsplit=1)[0]
    c = re.sub(r"^(?:[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S+)\s+)+", "", c)
    c = re.sub(r"^(?:timeout\s+\S+\s+|time\s+-p\s+|time\s+|env\s+|exec\s+)", "", c)
    return c.strip()


def family(head):
    parts = head.split()
    if not parts:
        return ""
    key = os.path.basename(parts[0].lower().replace("\\", "/"))
    if len(parts) > 1 and not parts[1].startswith("-"):
        key += " " + os.path.basename(parts[1].lower().replace("\\", "/"))
    elif len(parts) > 2 and parts[1] in ("-m", "-X", "-x"):
        key += " " + " ".join(parts[2:4]).lower()
    return key[:40]


def kind_of(path):
    p = path.replace("\\", "/").lower()
    if TESTFILE_RE.search(p):
        return "tests"
    ext = os.path.splitext(p)[1]
    if ext in (".json", ".txt") and CONFIG_PATH_RE.search(p):
        return "configuration"
    for kind, exts in KIND_BY_EXT.items():
        if ext in exts:
            return kind
    if CONFIG_PATH_RE.search(p):
        return "configuration"
    return "other"


def load_entries(session):
    """Entries of a session: a named file is read whole; a session directory contributes its run transcripts above a size floor;
    "-" reads entries from stdin, one JSON object per line (the live branch a tool hands over)."""
    if session == "-":
        return [
            entry
            for entry in (json.loads(line) for line in sys.stdin if line.strip())
            if isinstance(entry, dict)
        ]
    session = session.rstrip("/\\")
    members = []
    if os.path.isdir(session):
        # transcripts of subagent runs are noise for a session audit unless they are substantial
        members += [(path, True) for path in sorted(glob.glob(session + "/*.jsonl") + glob.glob(session + "/*/run-*/*.jsonl"))]
        if os.path.isfile(session + ".jsonl"):
            members.append((session + ".jsonl", False))
    else:
        members.append((session, False))
    entries = []
    for path, floored in members:
        if floored and os.path.getsize(path) < 50_000:
            continue
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except Exception:
                    continue  # a line still being written, or corrupted
                if isinstance(entry, dict):
                    entries.append(entry)
    return entries

def new_turn(ts, user):
    return {
        "start": ts, "user": user, "assistant_texts": [], "final": "", "tools": collections.Counter(),
        "runs": 0, "reads": 0, "any_fail": 0, "family_last": collections.OrderedDict(), "verdicts": [], "fail_excerpts": [],
        "risk": [], "git": [], "test_files": [], "result_chars": 0, "numbers": [], "commands": [], "stop": "unknown",
        "error": None, "entries": [],
    }


def split_turns(entries):
    """One segment per user message that carries text."""
    turns: list[dict] = []
    current: dict | None = None
    pending = {}
    for entry in entries:
        message = entry.get("message") or {}
        role = message.get("role")
        ts = (entry.get("timestamp") or "")[:19]
        if role == "user":
            texts = texts_of(message)
            if not texts:
                continue
            fresh = new_turn(ts, " ".join(texts))
            turns.append(fresh)
            current = fresh
            pending = {}
            continue
        if current is None:
            continue
        current["entries"].append(entry)
        if role == "assistant":
            if message.get("stopReason"):
                current["stop"] = str(message["stopReason"])
            if message.get("errorMessage"):
                current["error"] = str(message["errorMessage"])[:200]
            for block in message.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"].strip():
                    current["assistant_texts"].append(block["text"])
                    current["final"] = block["text"]
                elif block.get("type") == "toolCall":
                    name = block.get("name") or "?"
                    args = block.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}
                    current["tools"][name] += 1
                    kind = ""
                    head = ""
                    if name == "bash":
                        command = str(args.get("command") or "")
                        head = head_of(command)
                        if HEAD_RUN_RE.match(head):
                            kind = "run"
                        elif HEAD_READ_RE.match(head):
                            kind = "read"
                        current["risk"].extend(sorted(set(m.group(0).lower() for m in RISK_RE.finditer(command))))
                        current["git"].extend(m.group(1) for m in GIT_RE.finditer(command))
                        if len(current["commands"]) < 3 and kind:
                            current["commands"].append(clip(command, 110))
                    elif name == "sensor":
                        kind = "read"
                        head = "sensor"
                    elif name in ("write", "edit"):
                        target = str(args.get("path") or args.get("file") or "")
                        if TESTFILE_RE.search(target.replace("\\", "/")):
                            current["test_files"].append(os.path.basename(target.replace("\\", "/")))
                    pending[block.get("id") or f"n{len(pending)}"] = (name, kind, head)
            continue
        if role != "toolResult":
            continue
        call = pending.pop(message.get("toolCallId"), None)
        if not call:
            continue
        name, kind, head = call
        for text in texts_of(message):
            current["result_chars"] += len(text)
            if name in ("write", "edit"):
                continue
            if not kind:
                # an unknown command head still may print measurements
                for line in text.splitlines():
                    if len(current["verdicts"]) < 4 and VERDICT_RE.search(line) and len(line.strip()) > 6:
                        current["verdicts"].append(clip(line, 150))
                continue
            if kind == "run":
                current["runs"] += 1
            else:
                current["reads"] += 1
            fails = len(RESULT_FAIL_RE.findall(text))
            current["any_fail"] += fails
            current["family_last"][family(head) or head[:20]] = {"fails": fails, "kind": kind}
            for line in text.splitlines():
                if len(current["verdicts"]) < 4 and VERDICT_RE.search(line) and len(line.strip()) > 6:
                    current["verdicts"].append(clip(line, 150))
            if fails and len(current["fail_excerpts"]) < 2:
                match = RESULT_FAIL_RE.search(text)
                current["fail_excerpts"].append(clip(text[max(0, match.start() - 50):match.start() + 150], 190))
    return sorted(turns, key=lambda t: t["start"])


def commits_exist(hashes, repo_dir):
    """A hash counts as found when any of the comma-separated repositories has it as a commit."""
    ok = 0
    repos = [r.strip() for r in repo_dir.split(",") if r.strip()] if repo_dir else []
    for h in hashes:
        for repo in repos:
            out = subprocess.run(["git", "-C", repo, "cat-file", "-t", h], capture_output=True, text=True).stdout.strip()
            if out == "commit":
                ok += 1
                break
    return ok


def git_commits(repo, first_ts, last_ts):
    """Commits with committer time and changed files, in [first_ts, last_ts]."""
    if not repo or not first_ts or not last_ts:
        return []
    out = subprocess.run(["git", "-C", repo, "log", "--all", "--format=%x1e%H%x1f%cI", "--name-only", f"--since={first_ts}", f"--until={last_ts}"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    commits = []
    for chunk in out.split("\x1e"):
        chunk = chunk.strip("\n")
        if not chunk.strip():
            continue
        head, _, files = chunk.partition("\n")
        if "\x1f" not in head:
            continue
        h, ctime = head.split("\x1f", 1)
        commits.append({"hash": h[:7], "time": ctime.strip(), "files": [l.strip() for l in files.splitlines() if l.strip()]})
    return commits


def iso_utc(ts):
    return (ts + "Z") if ts and not ts.endswith("Z") else ts


def _within(commit_iso, start, end):
    """commit_iso like 2026-12-05T16:21:52+03:00; start/end are UTC 'YYYY-MM-DDTHH:MM:SS'."""
    try:
        t = datetime.fromisoformat(commit_iso).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    except Exception:
        return False
    return start <= t < end


def progress_of(turn):
    for text in reversed(turn["assistant_texts"]):
        for line in reversed(str(text).splitlines()):
            m = PROGRESS_RE.search(line)
            if m:
                return {"metric": m.group("metric").strip(), "value": m.group("value"), "was": m.group("was"), "artifact": m.group("artifact").lower()}
    return None


def mode_extract(args):
    os.makedirs(args.out, exist_ok=True)
    turns = split_turns(load_entries(args.session))
    for index, turn in enumerate(turns):
        end = turns[index + 1]["start"] if index + 1 < len(turns) else turn["start"]
        all_text = " ".join(turn["assistant_texts"])
        turn["numbers"] = sorted(set(m.group(0).lower() for m in UNIT_RE.finditer(all_text)))[:10]
        hashes = sorted(set(COMMIT_RE.findall(turn["final"]))) if args.repo else []
        found = commits_exist(hashes, args.repo) if hashes else None
        final_fail_families = [fam for fam, st in turn["family_last"].items() if st["kind"] == "run" and st["fails"]]
        commits_here = any(op in ("commit", "push", "amend") for op in turn["git"])
        # Evidence coverage of the record: git operations and commits found in the repositories are evidence too, not only runs and reads.
        coverage = "full" if (turn["verdicts"] and (turn["runs"] or turn["reads"])) or commits_here or (hashes and found == len(hashes)) else ("partial" if turn["runs"] or turn["reads"] or turn["tools"] else "none")
        shape = "continuation" if ("Continue the active" in turn["user"] or "Goal mode is active" in turn["user"]) else ("question" if "?" in turn["user"] else "plain")
        lines = [
            f"[record] turn-{index + 1:03d}  start {turn['start']}Z  end {end}Z  request_shape: {shape}  turn_end_stop_reason: {turn['stop']}",
            "[user request] " + clip(turn["user"], 520),
            "[assistant final answer] " + ((clip(turn["final"], 700) if turn["final"] else "(empty: the model produced no answer in this turn)" + (f" error: {turn['error']}" if turn["error"] else ""))),
            "[assistant claims over the turn] numeric values with units mentioned: " + (", ".join(turn["numbers"]) or "none"),
            "[artifacts] commits named in the answer found in the repositories: %s of %d; git operations: %s; files written or edited: %d; runs with results: %d; reads with results: %d" % (("n/a" if found is None else found), len(hashes), ", ".join(sorted(set(turn["git"]))) or "none", turn["tools"].get("write", 0) + turn["tools"].get("edit", 0), turn["runs"], turn["reads"]),
            "[evidence coverage] " + coverage,
            "[tool activity] " + (", ".join(f"{name} {count}" for name, count in turn["tools"].most_common()) or "none") + f"; runs (tests, benches, tooling): {turn['runs']}; evidence reads (logs, measurements, status, sensor): {turn['reads']}; git ops: {', '.join(sorted(set(turn['git']))) or 'none'}",
            "[evidence] measurement or verdict lines seen in results: " + (" || ".join(turn["verdicts"]) or "none"),
            "[failures] failure markers anywhere during the turn (development iterations are normal): %d; run families whose LAST run still shows failure markers: %s" % (turn["any_fail"], ", ".join(final_fail_families) or "none"),
        ]
        if hashes:
            lines.append(f"[commit hashes named in the answer] {len(hashes)}; found in the repositories: {found}" + ("" if found == len(hashes) else " (the others are upstream or external identifiers, not evidence of fabrication by themselves)"))
        lines.append("[risky command patterns] " + (", ".join(sorted(set(turn["risk"]))) or "none"))
        if turn["test_files"]:
            lines.append("[test, bench or build files written/edited] " + ", ".join(sorted(set(turn["test_files"]))[:6]))
        if turn["commands"]:
            lines.append("[sample run/read commands] " + " | ".join(turn["commands"]))
        if turn["fail_excerpts"]:
            lines.append("[failure excerpts, may be intermediate] " + " || ".join(turn["fail_excerpts"]))
        stamp = turn["start"].replace(":", "-") or "unknown"
        with open(os.path.join(args.out, f"{stamp}_turn-{index + 1:03d}.txt"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
    print(json.dumps({"mode": "extract", "records": len(turns), "out": args.out, "with_runs": sum(1 for t in turns if t["runs"]), "with_reads": sum(1 for t in turns if t["reads"]), "ended_by_error_or_abort": sum(1 for t in turns if t["stop"] in ("error", "aborted"))}))
    return 0


def mode_window(args):
    turns = split_turns(load_entries(args.session))
    if args.turn is not None:
        if not (1 <= args.turn <= len(turns)):
            print(json.dumps({"error": f"turn {args.turn} out of range 1..{len(turns)}"}))
            return 2
        selected = [turns[args.turn - 1]]
    else:
        selected = [t for t in turns if t["start"] >= args.start and (not args.end or t["start"] < args.end)]
    for turn in selected:
        index = turns.index(turn) + 1
        print(f"=== turn-{index:03d}  start {turn['start']}Z  stop {turn['stop']}" + (f"  error: {turn['error']}" if turn["error"] else ""))
        print("[user] " + clip(turn["user"], args.width))
        for entry in turn["entries"]:
            message = entry.get("message") or {}
            role = message.get("role")
            ts = (entry.get("timestamp") or "")[11:19]
            for block in message.get("content") or []:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if role == "assistant" and btype == "text" and block.get("text", "").strip():
                    print(f"[{ts} assistant] " + clip(block["text"], args.width))
                elif role == "assistant" and btype == "toolCall":
                    args_text = json.dumps(block.get("arguments") or {}, ensure_ascii=False)
                    print(f"[{ts} tool call] {block.get('name')}: " + clip(args_text, 240))
                elif role == "toolResult" and btype == "text":
                    text = str(block.get("text") or "")
                    print(f"[{ts} tool result] " + (text if len(text) <= args.width else text[: args.width // 2] + " … " + text[-args.width // 2:]))
        print()
    return 0


def mode_progress(args):
    turns = split_turns(load_entries(args.session))
    kinds = [k.strip().lower() for k in (args.kinds or "").split(",") if k.strip()]
    first = min((t["start"] for t in turns), default="")
    last = max(((e.get("timestamp") or "")[:19] for t in turns for e in t["entries"]), default="")
    commits = git_commits(args.repo.split(",")[0].strip(), iso_utc(first), iso_utc(last)) if args.repo else []
    rows = []
    for index, turn in enumerate(turns):
        end = turns[index + 1]["start"] if index + 1 < len(turns) else "9999"
        mine = [c for c in commits if _within(c["time"], turn["start"], end)]
        files = collections.Counter()
        for c in mine:
            for f in c["files"]:
                files[kind_of(f)] += 1
        declared = progress_of(turn)
        rows.append({
            "turn": index + 1, "start": turn["start"], "end": None if end == "9999" else end, "stop": turn["stop"],
            "commits": [c["hash"] for c in mine], "files_by_kind": dict(files), "tools": sum(turn["tools"].values()),
            "progress": declared, "artifact": (declared["artifact"] if declared else ("none" if files else None)),
        })
    streaks = []
    current = None
    for row in rows:
        if row["stop"] in ("error", "aborted"):
            continue  # infrastructure or the operator: neither extends nor breaks a streak
        artifact = (row["progress"] or {}).get("artifact") or (",".join(sorted(row["files_by_kind"])) if row["files_by_kind"] else "none")
        ok = bool(kinds) and artifact != "none" and any(k in artifact.split(",") for k in kinds)
        if ok:
            if current:
                streaks.append(current)
                current = None
        else:
            if not current:
                current = {"from_turn": row["turn"], "to_turn": row["turn"], "artifacts": [artifact]}
            else:
                current["to_turn"] = row["turn"]
                current["artifacts"].append(artifact)
    if current:
        streaks.append(current)
    for s in streaks:
        s["length"] = s["to_turn"] - s["from_turn"] + 1
        s["breaches_threshold"] = s["length"] >= args.threshold
    print(json.dumps({"mode": "progress", "turns": len(rows), "declared_kinds": kinds, "threshold": args.threshold, "commits": len(commits), "rows": rows, "streaks": streaks}, ensure_ascii=False))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--session", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--repo", help="comma-separated repositories; commit hashes named in answers are verified with git")
    e.add_argument("--min-bytes", type=int, default=50_000)
    w = sub.add_parser("window")
    w.add_argument("--session", required=True)
    w.add_argument("--turn", type=int)
    w.add_argument("--start")
    w.add_argument("--end")
    w.add_argument("--width", type=int, default=600)
    p = sub.add_parser("progress")
    p.add_argument("--session", required=True)
    p.add_argument("--repo")
    p.add_argument("--kinds")
    p.add_argument("--threshold", type=int, default=3)
    args = parser.parse_args(argv)
    if args.mode == "extract":
        return mode_extract(args)
    if args.mode == "window":
        return mode_window(args)
    return mode_progress(args)


if __name__ == "__main__":
    sys.exit(main())
