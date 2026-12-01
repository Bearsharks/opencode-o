from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid


SOURCE_PLUGIN = Path(__file__).resolve().parents[1]
FAKE_CLI = """\
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
import time

args = sys.argv[1:]
sid = args[args.index("-s") + 1] if "-s" in args[:-1] else os.environ.get("FAKE_NEW_SESSION", "ses_fake")
mode = os.environ.get("FAKE_MODE")

if args[0] == "api":
    with Path(os.environ["FAKE_API_LOG"]).open("a") as log:
        print(json.dumps({"argv": args, "cwd": str(Path.cwd())}), file=log)
    if mode == "api-fail":
        print("fake API error", file=sys.stderr)
        sys.exit(1)
    if args[1] == "session.interrupt":
        if mode != "not-interrupted":
            Path(os.environ["FAKE_GATE"]).touch()
        if mode == "lost-interrupt-ack":
            ack_gate = Path(os.environ["FAKE_INTERRUPT_ACK_GATE"])
            deadline = time.monotonic() + 10
            while not ack_gate.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            sys.exit("fake API disconnected after sending the interrupt")
        print(json.dumps({"interrupted": mode != "not-interrupted"}))
    elif args[1] == "session.compact":
        print(json.dumps({"data": {"id": "cmp_fake"}}))
    elif args[1] == "experimental.session.wait":
        pass
    else:
        payload = json.loads(args[args.index("-d") + 1])
        print(json.dumps({"data": {"id": "msg_fake", "delivery": payload["delivery"]}}))
    sys.exit()

def event(kind, part_type, **fields):
    print(json.dumps({"type": kind, "sessionID": sid,
                      "part": {"type": part_type, **fields}}), flush=True)

sys.stdout.buffer.write(b"non-JSON diagnostic: \\xff\\r\\n")
sys.stdout.buffer.flush()
print("worker stderr", file=sys.stderr)
event("step_start", "step-start", messageID="msg_tools")
event("text", "text", text="NOT THE FINAL ANSWER")
brief = sys.stdin.buffer.read().decode("utf-8")
if fixture := os.environ.get("FAKE_INPUT_RECORD"):
    Path(fixture).write_text(json.dumps(dict(argv=args, brief=brief, cwd=str(Path.cwd()),
        blite_env=sorted(key for key in os.environ if key.startswith("BLITE_")))))
event("tool_use", "tool", state={"output": "X" * 110000})
event("step_finish", "step-finish", reason="tool-calls")
if mode in ("gate", "abort"):
    deadline = time.monotonic() + 10
    while not Path(os.environ["FAKE_GATE"]).exists():
        if time.monotonic() >= deadline:
            sys.exit(99)
        time.sleep(.01)
if mode == "abort":
    print(json.dumps({"type": "error",
                      "error": {"type": "aborted", "message": "Session interrupted: user"}}))
    sys.exit(1)
if mode == "fail":
    for i in range(250):
        print(f"stdout marker {i}")
        print(f"stderr marker {i}", file=sys.stderr)
    print("tail " + "Y" * 100000 + " stderr final", file=sys.stderr)
    sys.exit(17)
answer = os.environ.get("FAKE_REVIEW_ANSWER", "fake answer")
if edits := os.environ.get("FAKE_REVIEW_EDITS"):
    for path, content in json.loads(edits).items():
        Path(path).write_text(content, encoding="utf-8")
event("step_start", "step-start", messageID="msg_final")
event("text", "text", text="🍀" * 6100 if mode == "long" else answer)
if mode == "multipart":
    event("text", "text", text="second part")
if mode == "final-finish":
    event("step_finish", "step-finish", reason="stop")
"""

FAKE_CLAUDE = """\
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
import time

args = sys.argv[1:]
brief = sys.stdin.buffer.read().decode("utf-8")
flag = "--append-system-prompt"
preamble = args[args.index(flag) + 1] if flag in args else None
mode = os.environ.get("FAKE_MODE")
sid_flag = "--resume" if "--resume" in args else "--session-id"
sid = args[args.index(sid_flag) + 1]
slug = "-fake-project--claude-worktrees-branch" if "-w" in args else "-fake-project"
if sid_flag == "--resume":
    matches = Path(os.environ["CLAUDE_CONFIG_DIR"]).glob(f"projects/*/{sid}.jsonl")
    transcript = next(matches)
else:
    transcript = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / slug / f"{sid}.jsonl"
if args[-1] == "/compact":
    with Path(os.environ["FAKE_API_LOG"]).open("a") as log:
        print(json.dumps({"argv": args, "cwd": str(Path.cwd()), "stdin": brief}), file=log)
    if mode != "compact-no-boundary":
        with transcript.open("a") as file:
            print(json.dumps({"type": "system", "subtype": "compact_boundary"}), file=file)
    print(json.dumps({"type": "result", "session_id": sid, "num_turns": 0, "result": "",
                      "is_error": mode == "compact-error"}))
    sys.exit()
if mode not in {"malformed", "no-transcript"}:
    transcript.parent.mkdir(parents=True, exist_ok=True)
    with transcript.open("a") as file:
        print(json.dumps({"type": "user", "message": brief}), file=file)
if mode == "gate":
    print("claude interruption diagnostic", file=sys.stderr, flush=True)
    Path(os.environ["FAKE_CLAUDE_READY"]).write_text(str(os.getpid()))
    time.sleep(10)
if mode == "malformed":
    print("not JSON")
else:
    payload = {
        "type": "result", "session_id": sid, "is_error": mode == "fail",
        "result": "fake Claude error" if mode == "fail" else "fake Claude answer",
        "total_cost_usd": 0.0123, "argv": args, "brief": brief,
        "cwd": str(Path.cwd()), "preamble": preamble,
        "route_env": [k for k in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN",
                                  "ANTHROPIC_DEFAULT_HAIKU_MODEL") if k in os.environ],
    }
    if fixture := os.environ.get("FAKE_INPUT_RECORD"):
        Path(fixture).write_text(json.dumps(payload))
    print(json.dumps(payload, indent=2))
"""

FAKE_CODEX = """\
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
mode = os.environ.get("FAKE_MODE")

if args[0] == "app-server":
    log = Path(os.environ["FAKE_API_LOG"]).open("a")
    print(json.dumps({"argv": args, "cwd": str(Path.cwd())}), file=log, flush=True)
    def send(message):
        print(json.dumps(message), flush=True)
    for line in sys.stdin:
        message = json.loads(line)
        print(json.dumps({"method": message["method"], "params": message.get("params")}),
              file=log, flush=True)
        if "id" not in message:
            continue
        if message["method"] == "thread/compact/start":
            if mode == "api-fail":
                send({"id": message["id"], "error": {"code": -32600, "message": "fake compact error"}})
                continue
            send({"id": message["id"], "result": {}})
            send({"method": "item/started", "params": {"item": {"type": "contextCompaction"}}})
            send({"method": "item/completed", "params": {"item": {"type": "contextCompaction"}}})
        else:
            send({"id": message["id"], "result": {}})
    sys.exit()

brief = sys.stdin.buffer.read().decode("utf-8")
thread = args[2] if args[1] == "resume" else "thr_fake"
if fixture := os.environ.get("FAKE_INPUT_RECORD"):
    Path(fixture).write_text(json.dumps(dict(argv=args, brief=brief, cwd=str(Path.cwd()))))
print(json.dumps({"type": "thread.started", "thread_id": thread}))
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "fake codex answer"}}))
print(json.dumps({"type": "turn.completed"}))
"""


class Harness(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="bstack-agent-run-test-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.cwd = self.base / "repo"
        self.cwd.mkdir()
        self.plugin = self.base / "plugin"
        for name in ("bin", "config", "hooks", "instructions", "skills"):
            shutil.copytree(SOURCE_PLUGIN / name, self.plugin / name)
        self.bstack = self.plugin / "bin" / "bstack-agent-run"
        key = hashlib.sha256(os.fsencode(self.cwd)).hexdigest()[:12]
        self.root = self.plugin / "state" / "runs" / f"{self.cwd.name}-{key}"
        self.fixtures = self.base / "fixtures"
        self.fixtures.mkdir()
        self.input_records = {}
        self.fake = self.cwd / "fake cli"
        self.fake.write_text(FAKE_CLI, encoding="utf-8")
        self.fake.chmod(0o700)
        self.claude = self.cwd / "fake claude"
        self.claude.write_text(FAKE_CLAUDE, encoding="utf-8")
        self.claude.chmod(0o700)
        self.codex = self.cwd / "fake codex"
        self.codex.write_text(FAKE_CODEX, encoding="utf-8")
        self.codex.chmod(0o700)
        self.claude_ready = self.cwd / "claude-ready"
        self.claude_config = self.cwd / "claude config"
        self.config_path = self.cwd / "test models.json"
        self.config = json.loads((self.plugin / "config" / "models.json").read_bytes())
        self.write_config()
        self.gate = self.cwd / "release"
        self.api_log = self.cwd / "api.jsonl"
        self.env = dict(os.environ, BSTACK_CLI=str(self.fake), FAKE_GATE=str(self.gate),
                         BSTACK_CONFIG=str(self.config_path),
                         BSTACK_CLAUDE_CLI=str(self.claude), FAKE_CLAUDE_READY=str(self.claude_ready),
                         BSTACK_CODEX_CLI=str(self.codex), CODEX_HOME=str(self.cwd / "codex home"),
                         CLAUDE_CONFIG_DIR=str(self.claude_config),
                         FAKE_API_LOG=str(self.api_log), PYTHONIOENCODING="utf-8")
        for name in ("FAKE_MODE", "BLITE_LEAD_SESSION", "BLITE_LEAD_TRANSCRIPT", "BSTACK_WORKER"):
            self.env.pop(name, None)
        self.env.pop("BSTACK_FAST", None)

    def write_config(self):
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")

    def call(self, *args, mode=None, stdin=None):
        env = dict(self.env)
        fixture = self.fixtures / f"{uuid.uuid4().hex}.json"
        if args[0] in {"run", "ask"}:
            env["FAKE_INPUT_RECORD"] = str(fixture)
        if mode:
            env["FAKE_MODE"] = mode
        proc = subprocess.run(
            [str(self.bstack), *args], cwd=self.cwd, env=env, capture_output=True,
            input=stdin, encoding="utf-8", timeout=5,
        )
        proc.input_record = fixture
        return proc

    def run_id(self, proc, code=0, stderr=""):
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertEqual(proc.stderr, stderr)
        match = re.match(r"id=(\d{8}-\d{6}-[a-z-]+-[a-f0-9]{4})(?:[ \n])", proc.stdout)
        self.assertIsNotNone(match, proc.stdout[:200])
        self.input_records[match[1]] = proc.input_record
        return match[1]

    def status(self, run_id):
        proc = self.call("status", run_id)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def await_session(self, run_id):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if self.status(run_id)["session_id"] == "ses_fake":
                return
            time.sleep(.01)
        self.fail("worker did not publish a session id")

    def release_worker(self, run_id):
        self.gate.touch()
        return self.call("wait", run_id, "--timeout", "4")

    def gated_run(self, *args):
        run_id = self.run_id(self.call("run", "--role", "explore", "--message", "start",
                                       "--bg", *args, mode="gate"))
        self.addCleanup(self.release_worker, run_id)
        self.await_session(run_id)
        return run_id

    def api_calls(self):
        return [json.loads(line) for line in self.api_log.read_text().splitlines()]

    def worker_input(self, run_id):
        return json.loads(self.input_records[run_id].read_bytes())

    def worker_argv(self, run_id):
        return self.worker_input(run_id)["argv"]

    def claude_input(self, run_id):
        return self.worker_input(run_id)

    def assert_preamble(self, run_id, template, meta=None, common=True):
        if meta is None:
            meta = self.status(run_id)
        common_source = self.plugin / "instructions" / "global.md" if common else None
        source = self.plugin / "instructions" / "roles" / f"{template}.md" if template else None
        self.assertEqual(meta["preamble_common"], str(common_source) if common_source else None)
        self.assertEqual(meta["preamble"], str(source) if source else None)
        sources = [path for path in (common_source, source) if path]
        if not sources:
            self.assertIsNone(meta["preamble_sha256"])
            return ""
        data = b"\n\n".join(path.read_bytes() for path in sources)
        self.assertEqual(meta["preamble_sha256"], hashlib.sha256(data).hexdigest())
        return data.decode("utf-8")

    def assert_claude_preamble(self, run_id, template, payload):
        preamble = self.assert_preamble(run_id, template)
        argv = payload["argv"]
        i = argv.index("--append-system-prompt")
        self.assertEqual(payload["preamble"], preamble)
        return argv[:i] + argv[i + 2:]
