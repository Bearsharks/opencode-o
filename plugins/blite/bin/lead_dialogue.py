"""Project the active Claude Code transcript into a local, stage-tagged lead log."""

import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile

SESSION = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
RECEIPT = "bstack-stage "
NOISE = ("<system-reminder>", "<local-command-", "<command-name>", "<task-notification>")
IDENTITY = ("BSTACK_LEAD_SESSION", "BSTACK_LEAD_TRANSCRIPT")


def json_line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def session_path(plugin, session):
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise ValueError("invalid Claude Code lead session ID")
    return plugin / "state" / "lead" / f"{session}.jsonl"


def environment():
    session, transcript = (os.environ.get(name) for name in IDENTITY)
    if not session or not transcript:
        raise ValueError("lead session unavailable; start or resume Claude Code with the blite plugin")
    return session, transcript


def hook(plugin):
    if os.environ.get("BSTACK_WORKER") == "1":
        return
    event = json.load(sys.stdin)
    session, transcript = event.get("session_id"), event.get("transcript_path")
    if not session or not transcript:
        return
    if event.get("hook_event_name") == "SessionStart":
        if env_file := os.environ.get("CLAUDE_ENV_FILE"):
            with open(env_file, "a", encoding="utf-8") as env:
                for name, value in zip(IDENTITY, (session, transcript)):
                    env.write(f"export {name}={shlex.quote(value)}\n")
    else:
        sync(plugin, session, transcript)


def trail(transcript, session):
    """Follow the active branch, including the pre-compaction parent, without replaying old branches."""
    entries, latest = {}, None
    with open(transcript, encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                break  # The harness may still be writing this last line.
            if line.startswith('{"type":"api-request'):
                continue  # Optional API observability records have no transcript UUID.
            entry = json.loads(line)
            uid = entry.get("uuid")
            if not uid or entry.get("isSidechain") or entry.get("sessionId", session) != session:
                continue
            entries[uid] = entry
            latest = uid
    active, visited = [], set()
    while latest in entries and latest not in visited:
        entry = entries[latest]
        active.append(entry)
        visited.add(latest)
        latest = (entry.get("logicalParentUuid") if entry.get("subtype") == "compact_boundary"
                  else None) or entry.get("parentUuid")
    return reversed(active)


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
        if text.startswith("<command-name>") and re.match(
                r"<command-name>/blite:blite-(?:mode|feature)</command-name>", text):
            args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
            if args and args[1]:
                parts.append({"type": "text", "text": args[1]})
        elif text and not text.lstrip().startswith(NOISE):
            parts.append({"type": "text", "text": text})
    return parts


def stage_receipt(entry, result, calls):
    wanted = calls.get(result.get("tool_use_id"))
    if result.get("is_error") or wanted is None:
        return None
    response = entry.get("toolUseResult")
    stdout = response.get("stdout", "") if isinstance(response, dict) else ""
    if not isinstance(stdout, str) or not stdout.startswith(RECEIPT):
        return None
    try:
        receipt = json.loads(stdout[len(RECEIPT):])
    except ValueError:
        return None
    if (not isinstance(receipt, dict) or set(receipt) != {"stage", "repo", "work"} or
            receipt["stage"] != wanted or not isinstance(receipt["repo"], str) or
            not isinstance(receipt["work"], str)):
        return None
    return receipt


def stage_call(tool_input):
    try:
        command = shlex.split(tool_input.get("command", ""))
    except (AttributeError, ValueError):
        return None
    if len(command) < 3 or Path(command[0]).name != "bstack-run" or command[1] != "stage":
        return None
    if command[2] == "1" and len(command) == 5 and command[3] == "--work":
        return 1
    if len(command) == 3:
        if command[2] == "end":
            return "end"
        if re.fullmatch(r"[1-9][0-9]*", command[2]):
            return int(command[2])
    return None


def project(entries):
    rows, active = [], None
    turn, pending = None, []
    ask_calls, stage_calls = set(), {}

    def record(uid, role, parts):
        if parts:
            row = {"id": uid, "turn": turn, "role": role, "parts": parts}
            if active:
                rows.append(dict(row, **active))
            else:
                pending.append(row)

    for entry in entries:
        kind, uid = entry.get("type"), entry["uuid"]
        if kind not in {"assistant", "user"}:
            continue
        blocks = (entry.get("message") or {}).get("content")
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        if not isinstance(blocks, list):
            continue
        blocks = [b for b in blocks if isinstance(b, dict)]
        if kind == "assistant":
            parts = []
            for b in blocks:
                if b.get("type") == "text" and isinstance(b.get("text"), str):
                    parts.append({"type": "text", "text": b["text"]})
                if b.get("type") != "tool_use":
                    continue
                params = b.get("input")
                if not isinstance(params, dict):
                    continue
                if b.get("name") == "AskUserQuestion":
                    ask_calls.add(b.get("id"))
                    parts.append({"type": "question", "question": dict(
                        (key, params[key]) for key in ("questions", "annotations") if key in params)})
                if b.get("name") == "Bash" and (stage := stage_call(params)) is not None:
                    stage_calls[b.get("id")] = stage
            record(uid, "lead", parts)
            continue
        if parts := user_parts(entry, blocks):
            turn, pending = uid, []
            record(uid, "user", parts)
            continue
        answers = []
        for result in blocks:
            if result.get("type") != "tool_result":
                continue
            if receipt := stage_receipt(entry, result, stage_calls):
                if receipt == active or (receipt["stage"] == "end" and not active):
                    continue
                rows.append(dict(receipt, id=uid, turn=turn, type="stage"))
                active = None if receipt["stage"] == "end" else receipt
                if active and receipt["stage"] == 1:
                    # The feature request started this turn, before the lead could mark it.
                    rows.extend(dict(row, **active) for row in pending
                                if row["role"] == "user")
                pending = []
            elif result.get("tool_use_id") in ask_calls and not result.get("is_error"):
                answers.append({"type": "answer", "answer": result.get("content")})
        record(uid, "user", answers)
    return rows, active


def pending_dialogue(rows, active, delivered_ids):
    """Select an ordered delta locally from message IDs already delivered to one reviewer."""
    if not active:
        return []
    delivered = set(delivered_ids)
    return [row for row in rows if row.get("role") and row["id"] not in delivered
            and all(row[key] == active[key] for key in ("repo", "work", "stage"))]


def sync(plugin, session, transcript, *, start=False):
    """Atomically update the local projection; repeated hook events do not duplicate rows."""
    path = session_path(plugin, session)
    if not start and not path.is_file():
        return [], None
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        rows, stage = project(trail(transcript, session))
        data = "".join(json_line(row) + "\n" for row in rows)
        if not path.exists() or data != path.read_text(encoding="utf-8"):
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             delete=False) as output:
                temporary = Path(output.name)
                try:
                    output.write(data)
                    output.close()
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
        return rows, stage
    finally:
        os.close(directory)
