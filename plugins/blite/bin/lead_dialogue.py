"""Append a lead's feature dialogue from its Claude Code transcript to a stage-tagged log.

Each lead session has one JSONL log. Lines are only ever appended. A stage line
starts a stage; message lines after it carry that stage. Every line has an
increasing `seq`, which readers use as a delivery cursor.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import sys

SESSION = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
NOISE = ("<system-reminder>", "<local-command-", "<command-message>", "<command-name>", "<task-notification>")
IDENTITY = ("BLITE_LEAD_SESSION", "BLITE_LEAD_TRANSCRIPT")
SCOPE = ("stage", "work", "checkout")


class Broken(Exception):
    """The transcript or the log cannot be matched; nothing was appended."""


def json_line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def log_path(state, session):
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise ValueError("invalid Claude Code lead session ID")
    return state / "lead" / f"{session}.jsonl"


def environment():
    session, transcript = (os.environ.get(name) for name in IDENTITY)
    if not session or not transcript:
        raise ValueError("lead session unavailable; start or resume Claude Code with the blite plugin")
    return session, transcript


def hook(state):
    if os.environ.get("BSTACK_WORKER") == "1":
        return 0
    event = json.load(sys.stdin)
    session, transcript = event.get("session_id"), event.get("transcript_path")
    if not session or not transcript:
        return 0
    if event.get("hook_event_name") == "SessionStart":
        if env_file := os.environ.get("CLAUDE_ENV_FILE"):
            with open(env_file, "a", encoding="utf-8") as env:
                for name, value in zip(IDENTITY, (session, transcript)):
                    env.write(f"export {name}={shlex.quote(value)}\n")
        return 0
    try:
        sync(state, session, transcript)
    except Broken:
        pass  # Keep the saved log; a plan review reports the mismatch when it needs the log.
    return 0


def trail(transcript):
    """Return the active branch, oldest first, following the pre-compaction parent."""
    entries, latest = {}, None
    with open(transcript, encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                break  # The harness may still be writing this last line.
            if line.startswith('{"type":"api-request'):
                continue  # Optional API observability records have no transcript UUID.
            try:
                entry = json.loads(line)
            except ValueError as error:
                raise Broken("unreadable transcript line") from error
            uid = entry.get("uuid")
            if not uid or entry.get("isSidechain"):
                continue
            entries[uid] = entry
            latest = uid
    active, visited = [], set()
    while latest is not None:
        entry = entries.get(latest)
        if entry is None or latest in visited:
            raise Broken("the transcript does not contain the whole active conversation")
        active.append(entry)
        visited.add(latest)
        latest = (entry.get("logicalParentUuid") if entry.get("subtype") == "compact_boundary"
                  else None) or entry.get("parentUuid")
    return active[::-1]


def user_parts(entry, blocks):
    if entry.get("isMeta") or entry.get("isCompactSummary") or entry.get("isVisibleInTranscriptOnly"):
        return []
    if any(block.get("type") == "tool_result" for block in blocks):
        return []
    parts = []
    for block in blocks:
        if block.get("type") in {"image", "document"}:
            # Keep the fact of an attachment, not embedded data or private file paths.
            parts.append({"type": "attachment", "kind": block["type"]})
        if block.get("type") != "text" or not isinstance(text := block.get("text"), str):
            continue
        if text.lstrip().startswith(("<command-message>", "<command-name>")):
            # Keep only the request typed after a blite command; other slash commands are not dialogue.
            if re.search(r"<command-name>/blite:blite-(?:mode|feature)</command-name>", text):
                args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
                if args and args[1]:
                    parts.append({"type": "text", "text": args[1]})
        elif text and not text.lstrip().startswith(NOISE):
            parts.append({"type": "text", "text": text})
    return parts


def messages(entries):
    """The user's words and what the lead showed, in branch order, keyed by transcript UUID."""
    rows, turn, questions = [], None, set()
    for entry in entries:
        kind, uid = entry.get("type"), entry["uuid"]
        if kind not in {"assistant", "user"}:
            continue
        blocks = (entry.get("message") or {}).get("content")
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        if not isinstance(blocks, list):
            continue
        blocks = [block for block in blocks if isinstance(block, dict)]
        if kind == "assistant":
            parts = []
            for block in blocks:
                if block.get("type") == "text" and isinstance(block.get("text"), str):
                    parts.append({"type": "text", "text": block["text"]})
                params = block.get("input")
                if (block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion"
                        and isinstance(params, dict)):
                    questions.add(block.get("id"))
                    parts.append({"type": "question", "question": {
                        key: params[key] for key in ("questions", "annotations") if key in params}})
            if parts:
                rows.append({"id": uid, "turn": turn, "role": "lead", "parts": parts})
            continue
        if parts := user_parts(entry, blocks):
            turn = uid
            rows.append({"id": uid, "turn": turn, "role": "user", "parts": parts})
            continue
        answers = [{"type": "answer", "answer": block.get("content")} for block in blocks
                   if block.get("type") == "tool_result" and block.get("tool_use_id") in questions
                   and not block.get("is_error")]
        if answers:
            rows.append({"id": uid, "turn": turn, "role": "user", "parts": answers})
    return rows


@contextmanager
def locked_log(state, session):
    path = log_path(state, session)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        yield path
    finally:
        os.close(directory)


def read_log(path):
    """Read every complete line, dropping a tail a crash left unfinished."""
    if not path.exists():
        return None
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        data = data[:data.rfind(b"\n") + 1]
        with path.open("r+b") as stream:
            stream.truncate(len(data))
    try:
        return [json.loads(line) for line in data.decode("utf-8").splitlines()]
    except ValueError as error:
        raise Broken("the lead log is damaged") from error


def active_stage(rows):
    stages = [row for row in rows if row.get("type") == "stage"]
    return stages[-1] if stages and stages[-1]["stage"] != "end" else None


def append(path, rows, new):
    seq = rows[-1]["seq"] if rows else 0
    lines = []
    for row in new:
        seq += 1
        row = dict(row, seq=seq)
        rows.append(row)
        lines.append(json_line(row) + "\n")
    if lines:
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
        with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf-8") as stream:
            stream.write("".join(lines))
            stream.flush()
            os.fsync(stream.fileno())


def record(path, rows, entries):
    """Append messages after the last point the log already knows, under the active stage."""
    active = active_stage(rows)
    if not active:
        return
    order = {entry["uuid"]: index for index, entry in enumerate(entries)}
    if active["anchor"] is not None and active["anchor"] not in order:
        raise Broken("the active stage began on a conversation branch that is no longer current")
    known = {row["id"] for row in rows if "id" in row}
    marks = [order[uid] for uid in known | {row.get("anchor") for row in rows} if uid in order]
    frontier = max(marks + [order.get(active["anchor"], -1)])
    scope = {key: active[key] for key in SCOPE}
    append(path, rows, [dict(row, **scope) for row in messages(entries)
                        if order[row["id"]] > frontier and row["id"] not in known])


def sync(state, session, transcript):
    """Append new dialogue for an existing log. Return its rows, active stage, and branch IDs."""
    path = log_path(state, session)
    if not path.exists():
        return [], None, set()
    with locked_log(state, session):
        rows = read_log(path) or []
        entries = trail(transcript)
        record(path, rows, entries)
        return rows, active_stage(rows), {entry["uuid"] for entry in entries}


def begin_stage(state, session, transcript, decide):
    """Record dialogue so far under the old stage, then append the stage `decide` returns.

    `decide(rows, active)` validates the change and returns the new stage's
    scope, or None for no change. A first stage takes in the current turn's
    request, which the lead answers by starting the stage.
    """
    with locked_log(state, session) as path:
        rows = read_log(path) or []
        entries = trail(transcript)
        record(path, rows, entries)
        scope = decide(rows, active_stage(rows))
        if scope is None:
            return rows, active_stage(rows)
        anchor = entries[-1]["uuid"] if entries else None
        if scope["stage"] == 1:
            users = [row for row in messages(entries) if row["role"] == "user" and row["id"] == row["turn"]]
            uids = [entry["uuid"] for entry in entries]
            start = uids.index(users[-1]["id"]) if users else len(uids)
            anchor = uids[start - 1] if start > 0 else None
        stamp = datetime.now(timezone.utc).isoformat()
        append(path, rows, [dict(scope, type="stage", anchor=anchor, at=stamp)])
        record(path, rows, entries)
        return rows, active_stage(rows)
