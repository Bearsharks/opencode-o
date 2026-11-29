import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import Harness  # noqa: E402


@unittest.skipUnless(shutil.which("git"), "git not installed")
class BliteFlowTest(Harness):
    def setUp(self):
        super().setUp()
        self.session = str(uuid.uuid4())
        self.transcript = self.base / "synthetic lead transcript.jsonl"
        self.transcript.touch()
        self.parent = None
        self.env.update(BLITE_LEAD_SESSION=self.session, BLITE_LEAD_TRANSCRIPT=str(self.transcript))
        self.log = self.plugin / "state" / "flow" / "lead" / f"{self.session}.jsonl"

    # Synthetic lead conversation

    def say(self, kind, content=None, *, parent="chain", **extra):
        uid = uuid.uuid4().hex
        entry = dict(type=kind, sessionId=self.session, uuid=uid,
                     parentUuid=self.parent if parent == "chain" else parent, **extra)
        if content is not None:
            entry["message"] = {"role": kind, "content": content}
        with self.transcript.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if not entry.get("isSidechain"):
            self.parent = uid
        return uid

    def flow(self, *args, stdin=None, **env):
        fixture = self.fixtures / f"{uuid.uuid4().hex}.json"
        proc = subprocess.run([str(self.flow_bin), *args], cwd=self.cwd, input=stdin,
                              env=dict(self.env, FAKE_INPUT_RECORD=str(fixture), **env),
                              capture_output=True, text=True, timeout=60)
        proc.input_record = fixture
        return proc

    @property
    def flow_bin(self):
        return self.plugin / "bin" / "blite-flow"

    def stage(self, *args):
        tool = uuid.uuid4().hex
        command = shlex.join([str(self.flow_bin), "stage", *args])
        self.say("assistant", [{"type": "tool_use", "id": tool, "name": "Bash", "input": {"command": command}}])
        proc = self.flow("stage", *args)
        self.say("user", [{"type": "tool_result", "tool_use_id": tool, "content": proc.stdout}])
        return proc

    def advance(self, *numbers):
        for number in numbers:
            proc = self.stage(str(number))
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def hook(self, kind):
        event = {"hook_event_name": kind, "session_id": self.session, "transcript_path": str(self.transcript)}
        proc = subprocess.run([str(self.flow_bin), "_lead-hook"], cwd=self.cwd, env=self.env,
                              input=json.dumps(event), capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def rows(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def messages(self):
        return [row for row in self.rows() if row.get("role")]

    # Repository and reviews

    def feature_repo(self, name="feature"):
        folder = self.cwd / ".bstack" / name
        folder.mkdir(parents=True)
        for file in ("index.md", "checks.md"):
            (folder / file).write_text(f"Draft {file}\n", encoding="utf-8")
        self.git("init", "-qb", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.org")
        self.git("add", ".")
        self.git("commit", "-qm", "drafts")
        return (f".bstack/{name}/index.md", f".bstack/{name}/checks.md")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.cwd, text=True).strip()

    def commit(self, path, text):
        (self.cwd / path).write_text(text, encoding="utf-8")
        self.git("add", "--", path)
        self.git("commit", "-qm", f"edit {path}")
        return self.git("rev-parse", "HEAD")

    def review(self, *target, answer=None, mode=None, edits=None, code=0, bg=False):
        env = {"FAKE_REVIEW_ANSWER": answer or f"STATUS: done\nEVIDENCE: nothing missed | {self.git('rev-parse', 'HEAD')}",
               "FAKE_NEW_SESSION": f"reviewer-{uuid.uuid4().hex[:8]}"}
        if mode:
            env["FAKE_MODE"] = mode
        if edits:
            env["FAKE_REVIEW_EDITS"] = json.dumps(edits)
        proc = self.flow("plan-review", *target, *(["--bg"] if bg else []), **env)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        proc.run = re.match(r"id=(\S+)\n", proc.stdout)[1]
        return proc

    def refused(self, proc, reason):
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(reason, proc.stderr)
        self.assertFalse(proc.input_record.exists())

    def brief(self, proc):
        return json.loads(proc.input_record.read_bytes())["brief"]

    def received(self, proc):
        brief = self.brief(proc)
        if "```jsonl\n" not in brief:
            return []
        block = brief.split("```jsonl\n", 1)[1].split("\n```", 1)[0]
        return [json.loads(line)["id"] for line in block.splitlines()]

    def implement(self, *args, role="impl", error=None):
        existing = set(self.root.glob("*")) if self.root.exists() else set()
        proc = self.call(*(args or ("run", "--role", role)), "--message", "implement")
        if error is None:
            return self.run_id(proc)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(error, proc.stderr)
        self.assertEqual(set(self.root.glob("*")) if self.root.exists() else set(), existing)

    # Tests

    def test_stages_tag_an_append_only_log_of_the_feature_dialogue(self):
        self.git("init", "-qb", "main")
        self.say("user", "Not feature dialogue")
        self.hook("Stop")
        self.assertFalse(self.log.exists())
        prompt = self.say("user", "  왁스 버터를 만들자.\n두 줄째.  ")
        began = self.stage("1", "--work=.bstack/wax")
        self.assertEqual(began.returncode, 0, began.stderr)
        proposal = self.say("assistant", [{"type": "thinking", "thinking": "internal"},
                                          {"type": "text", "text": "첫 번째 제안"}])
        question = self.say("assistant", [{"type": "tool_use", "id": "ask_1", "name": "AskUserQuestion",
                                           "input": {"questions": [{"question": "어느 쪽?"}]}}])
        answer = self.say("user", [{"type": "tool_result", "tool_use_id": "ask_1", "content": "노랑"}])
        self.say("user", [{"type": "tool_result", "tool_use_id": "other", "content": "private tool output"}])
        self.say("assistant", "Sidechain text", isSidechain=True)
        self.hook("Stop")
        first = self.log.read_bytes()
        self.hook("Stop")
        self.assertEqual(self.log.read_bytes(), first)
        self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)
        stage_one = self.messages()
        self.assertEqual([row["id"] for row in stage_one], [prompt, proposal, question, answer])
        self.assertEqual({(row["stage"], row["work"], row["checkout"]) for row in stage_one},
                         {(1, ".bstack/wax", str(self.cwd))})
        self.assertEqual(stage_one[0]["parts"], [{"type": "text", "text": "  왁스 버터를 만들자.\n두 줄째.  "}])
        self.assertEqual(stage_one[3]["parts"], [{"type": "answer", "answer": "노랑"}])
        self.assertNotIn("private tool output", self.log.read_text(encoding="utf-8"))

        self.assertIn("advance one step", self.stage("3").stderr)
        self.assertIn("finish the current feature", self.stage("2", "--work", ".bstack/other").stderr)
        self.assertEqual(self.stage("2", "--work", ".bstack/wax").returncode, 0)
        self.assertIn("do not go backward", self.stage("1", "--work", ".bstack/wax").stderr)
        self.say("system", parent=None, subtype="compact_boundary", logicalParentUuid=self.parent)
        self.say("user", "A synthetic summary", isCompactSummary=True)
        architecture = self.say("assistant", [{"type": "text", "text": "설계 제안"}])
        self.hook("PreCompact")
        self.advance(3)
        later = [self.say("user", "검증은 화면으로 하자."), self.say("assistant", "화면으로 확인")]
        self.hook("Stop")
        rows = self.rows()
        self.assertTrue(self.log.read_bytes().startswith(first))
        self.assertEqual([row["seq"] for row in rows], list(range(1, len(rows) + 1)))
        self.assertEqual([(row["id"], row["stage"]) for row in self.messages()],
                         [(prompt, 1), (proposal, 1), (question, 1), (answer, 1), (architecture, 2),
                          (later[0], 3), (later[1], 3)])
        self.assertEqual([row["stage"] for row in rows if row.get("type") == "stage"], [1, 2, 3])

        self.advance("end")
        self.say("user", "After closing")
        self.assertIn("already closed", self.stage("1", "--work", ".bstack/wax").stderr)
        self.hook("Stop")
        self.assertNotIn("After closing", self.log.read_text(encoding="utf-8"))

    def test_broken_transcript_keeps_the_log_and_rewound_dialogue_is_not_reused(self):
        self.feature_repo()
        prompt = self.say("user", "Make the feature")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        proposal = self.say("assistant", "Proposal A")
        approval = self.say("user", "Approve A")
        self.hook("Stop")
        saved = self.log.read_bytes()
        lines = self.transcript.read_text(encoding="utf-8")
        self.say("user", "Orphan", parent="missing-parent")
        self.hook("Stop")
        self.assertEqual(self.log.read_bytes(), saved)
        self.refused(self.flow("plan-review", "prd"), "cannot verify the lead dialogue")
        self.transcript.write_text(lines, encoding="utf-8")
        self.parent = approval

        first = self.review("prd")
        self.assertEqual(self.received(first), [prompt, proposal, approval])
        self.parent = proposal  # The user rewinds to before the approval and answers differently.
        changed = self.say("user", "Make it B instead")
        self.refused(self.flow("plan-review", "ask", first.run), "since rewound; start a new plan review")
        fresh = self.review("prd")
        self.assertEqual(self.received(fresh), [prompt, proposal, changed])

    def test_plan_review_pins_head_and_delivers_the_current_stage_after_the_cursor(self):
        prd, checks = self.feature_repo()
        sha = self.git("rev-parse", "HEAD")
        prompt = self.say("user", "제품 요구사항")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        proposal = self.say("assistant", "Stage 1 proposal")
        approval = self.say("user", "동의합니다.")
        self.refused(self.flow("plan-review", "checks"), "no plan review; run blite-flow plan-review prd")
        (self.cwd / prd).write_text("Uncommitted PRD draft\n", encoding="utf-8")
        self.refused(self.flow("plan-review", "prd"), "commit the draft")
        self.git("add", "--", prd)
        self.git("restore", "--source=HEAD", "--worktree", "--", prd)
        self.refused(self.flow("plan-review", "prd"), "commit the draft")
        self.git("restore", "--staged", "--", prd)
        (self.cwd / prd).chmod(0o755)
        self.refused(self.flow("plan-review", "prd"), "commit the draft")
        (self.cwd / prd).chmod(0o644)

        first = self.review("prd")  # No Stop hook ran after the approval.
        brief = self.brief(first)
        self.assertIn(f"Candidate: {sha}:{prd}\n", brief)
        self.assertNotIn("Previous approved version", brief)
        self.assertEqual(self.received(first), [prompt, proposal, approval])
        self.assertIn("STATUS: done", first.stdout)
        direct = self.call("ask", first.run, "--message", "unrecorded input")
        self.assertEqual(direct.returncode, 2)
        self.assertIn("takes input only from the tool that started it", direct.stderr)
        self.assertEqual(self.call("steer", first.run, "--message", "x").returncode, 4)

        repeat = self.review("ask", first.run)
        self.assertEqual(self.received(repeat), [])
        self.assertIn("previously supplied in this reviewer session", self.brief(repeat))
        followup = self.say("user", "새 변경을 승인합니다.")
        self.review("ask", first.run, mode="fail", code=17)
        self.assertEqual(self.received(self.review("ask", first.run)), [followup])
        background = self.say("user", "백그라운드 검수 근거")
        running = self.review("ask", first.run, mode="gate", bg=True)
        self.refused(self.flow("plan-review", "ask", first.run), "running turn")
        self.gate.touch()
        self.assertEqual(self.call("wait", running.run, "--timeout", "4").returncode, 0)
        self.assertEqual(self.received(running), [background])
        self.assertEqual(self.received(self.review("ask", running.run)), [])
        replacement = self.review("prd")
        self.assertEqual(self.received(replacement), [prompt, proposal, approval, followup, background])

        self.advance(2)
        self.say("assistant", "Architecture only")
        self.advance(3)
        check_rows = [self.say("assistant", "검증 제안"), self.say("user", "검증 제안 승인")]
        self.refused(self.flow("plan-review", "checks", first.run), "takes no ID")
        verification = self.review("checks")
        self.assertEqual(self.received(verification), check_rows)
        self.assertIn(f"Approved requirements: {sha}:{prd}\n", self.brief(verification))

        newer = self.commit(prd, "Revised requirements\n")
        self.refused(self.flow("plan-review", "ask", verification.run), "differs from the approved version")
        amendment = self.review("ask", first.run)
        self.assertIn(f"Candidate: {newer}:{prd}\n", self.brief(amendment))
        self.assertIn(f"Previous approved version: {sha}:{prd}\n", self.brief(amendment))
        self.assertEqual(self.received(amendment), check_rows)
        self.implement(error="implementation starts at stage 4")
        self.advance(4)
        self.implement(error="review it against the current approved requirements")
        refreshed = self.review("ask", verification.run)
        self.assertIn(f"Approved requirements: {newer}:{prd}\n", self.brief(refreshed))
        self.assertEqual(self.received(refreshed), [])
        impl = self.implement()
        implementation = self.worker_input(impl)["brief"]
        self.assertIn(f"`{checks}`: `{newer}:{checks}`", implementation)
        self.assertIn(f"`{prd}`: `{newer}:{prd}`", implementation)
        self.assertNotIn("```jsonl", implementation)
        self.assertEqual(self.status(impl)["guard"], {"work": ".bstack/feature", "checkout": str(self.cwd)})
        self.implement(role="hard")
        self.implement("ask", impl)

        changed = self.commit(checks, "Changed threshold\n")
        self.implement(error="checks.md differs from the approved version")
        manual = self.call("run", "--role", "feature-review", "--message", f"Candidate: {changed}:{checks}")
        self.run_id(manual)
        self.implement(error="checks.md differs from the approved version")
        self.implement("ask", impl, error="checks.md differs from the approved version")
        self.say("user", "임계값 변경을 승인합니다.")
        self.review("ask", verification.run)
        self.implement("ask", impl)

    def test_gate_is_bound_to_the_feature_checkout_and_survives_archival(self):
        prd, checks = self.feature_repo()
        self.say("user", "Build it")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        self.say("assistant", "PRD proposal")
        self.review("prd", edits={prd: "Corrected PRD\n"})
        self.advance(2, 3)
        self.say("assistant", "Checks proposal")
        self.review("checks", edits={checks: "fixed\n", "product.txt": "outside the candidate\n"})
        self.advance(4)
        self.implement(error="one commit on the draft changing only the candidate")
        self.say("user", "Approve the checks again")
        self.review("checks")
        bound = self.implement()
        self.implement(error="without --worktree", *("run", "--role", "impl", "--worktree"))

        linked = self.base / "linked checkout"
        self.git("worktree", "add", "-q", "--detach", str(linked))
        repo, self.cwd = self.cwd, linked
        self.implement(error="work from its checkout")
        self.implement("ask", bound, error="original checkout")
        self.cwd = repo

        self.advance(5)
        (self.cwd / ".bstack" / "archive").mkdir()
        self.git("mv", ".bstack/feature", ".bstack/archive/feature")
        self.git("commit", "-qm", "archive the work folder")
        shipping = self.implement()
        self.assertIn("`.bstack/archive/feature/checks.md`", self.worker_input(shipping)["brief"])
        (self.cwd / ".bstack" / "feature").mkdir()
        self.implement(error="expected one work folder")
        (self.cwd / ".bstack" / "feature").rmdir()

        for name in ("BLITE_LEAD_SESSION", "BLITE_LEAD_TRANSCRIPT"):
            self.env.pop(name)
        unrelated = self.implement()  # Ordinary work in a session without a feature.
        self.assertNotIn("guard", self.status(unrelated))
        self.implement("ask", bound, error="from the lead session recording its stages")


if __name__ == "__main__":
    unittest.main()
