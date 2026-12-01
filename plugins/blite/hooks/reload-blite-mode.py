#!/usr/bin/env python3
"""SessionStart(compact) hook: tell the lead to invoke the blite-mode skill again after a compaction.

A compaction summary keeps the gist of the rules, not the rules. When /blite:blite-mode ran
earlier in the session, the skill lists the documents the lead must read again. The note also
names the playbook, step, and bstack folder that blite-flow recorded for this session.
"""
import json
import subprocess
import sys
from pathlib import Path

FLOW = Path(__file__).resolve().parent.parent / "bin" / "blite-flow"

COMMAND = "<command-name>/blite:blite-mode</command-name>"

NOTE = ("/blite:blite-mode ran in this session before the compaction. Before anything else, "
        "invoke the blite-mode skill (blite:blite-mode) with the Skill tool and follow it.")


def user_texts(entry):
    # Only what the user sent. Tool results and assistant text can quote the command.
    if entry.get("type") != "user":
        return []
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
    return []


def blite_mode_ran(transcript):
    with open(transcript, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if COMMAND not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if any(COMMAND in text for text in user_texts(entry)):
                return True
    return False


def recorded_flow(event):
    try:
        proc = subprocess.run([sys.executable, str(FLOW), "_lead-status"], input=json.dumps(event),
                              capture_output=True, text=True, timeout=5)
        status = json.loads(proc.stdout) if proc.returncode == 0 and proc.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return "blite-flow could not report this session's flow; ask the user where the work stands."
    if not status:
        return "blite-flow has no active flow for this session."
    return (f"blite-flow records this session at step {status['stage']} of `{status['playbook']}`, "
            f"bstack folder `{status['work']}` in `{status['checkout']}`.")


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    transcript = event.get("transcript_path") if isinstance(event, dict) else None
    if not transcript or not Path(transcript).is_file() or not blite_mode_ran(transcript):
        return
    json.dump({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                      "additionalContext": f"{NOTE} {recorded_flow(event)}"}},
              sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
