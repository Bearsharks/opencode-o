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
        # Reviews compare the checkout before and after; keep the fake reviewer's gate outside it.
        self.gate = self.base / "release"
        self.env["FAKE_GATE"] = str(self.gate)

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

    def compaction_note(self, transcript):
        event = {"hook_event_name": "SessionStart", "source": "compact",
                 "session_id": self.session, "transcript_path": str(transcript)}
        proc = subprocess.run([sys.executable, str(self.plugin / "hooks" / "reload-blite-mode.py")],
                              cwd=self.cwd, env=self.env, input=json.dumps(event),
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def rows(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def messages(self):
        return [row for row in self.rows() if row.get("role")]

    # Repository and reviews

    def feature_repo(self, name="feature"):
        folder = self.cwd / ".bstack" / name
        folder.mkdir(parents=True)
        for file in ("index.md", "design.md"):
            (folder / file).write_text(f"Draft {file}\n", encoding="utf-8")
        self.git("init", "-qb", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.org")
        self.git("add", ".")
        self.git("commit", "-qm", "drafts")
        return (f".bstack/{name}/index.md", f".bstack/{name}/design.md")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.cwd, text=True).strip()

    def commit(self, path, text):
        (self.cwd / path).write_text(text, encoding="utf-8")
        self.git("add", "--", path)
        self.git("commit", "-qm", f"edit {path}")
        return self.git("rev-parse", "HEAD")

    def review_env(self, answer=None, mode=None, edits=None):
        env = {"FAKE_REVIEW_ANSWER": answer or "STATUS: done\nEVIDENCE: nothing missed",
               "FAKE_NEW_SESSION": f"reviewer-{uuid.uuid4().hex[:8]}"}
        if mode:
            env["FAKE_MODE"] = mode
        if edits:
            env["FAKE_REVIEW_EDITS"] = json.dumps(edits)
        return env

    def review(self, *target, answer=None, mode=None, edits=None, code=0):
        proc = self.flow("plan-review", *target, **self.review_env(answer, mode, edits))
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        proc.run = re.match(r"id=(\S+)\n", proc.stdout)[1]
        proc.verdict = proc.stdout.rstrip("\n").rsplit("\n", 1)[-1]
        return proc

    def start_review(self, *target, **options):
        """A plan review held open by the fake reviewer until the gate file appears."""
        fixture = self.fixtures / f"{uuid.uuid4().hex}.json"
        env = dict(self.env, FAKE_INPUT_RECORD=str(fixture), **self.review_env(mode="gate", **options))
        proc = subprocess.Popen([str(self.flow_bin), "plan-review", *target], cwd=self.cwd, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc.run = re.match(r"id=(\S+)\n", proc.stdout.readline())[1]
        proc.input_record = fixture
        return proc

    def finish(self, proc):
        self.gate.touch()
        out, err = proc.communicate(timeout=30)
        self.gate.unlink()
        proc.verdict = out.rstrip("\n").rsplit("\n", 1)[-1]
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

    def implement(self):
        return self.run_id(self.call("run", "--role", "impl", "--message", "implement"))

    # Tests

    def test_compaction_note_names_the_recorded_flow_step_and_work_folder(self):
        self.feature_repo("wax")
        ran = self.base / "blite-mode ran.jsonl"
        ran.write_text(json.dumps({"type": "user", "message": {
            "content": "<command-name>/blite:blite-mode</command-name> 왁스 버터를 만들자."}}) + "\n", encoding="utf-8")
        self.say("user", "왁스 버터를 만들자.")
        before = self.compaction_note(ran)
        self.assertIn("invoke the blite-mode skill", before)
        self.assertIn("no active flow for this session", before)
        self.assertEqual(self.stage("1", "--work=.bstack/wax").returncode, 0)
        self.assertIn(f"step 1 of `skills/blite-mode/references/feature.md`, bstack folder `.bstack/wax` "
                      f"in `{self.cwd}`", self.compaction_note(ran))
        self.advance("end")
        self.assertIn("no active flow for this session", self.compaction_note(ran))

    def test_stages_tag_an_append_only_log_of_the_feature_dialogue(self):
        self.feature_repo("wax")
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
        moved = self.stage("2", "--work", ".bstack/wax")  # No plan review is needed to move on.
        self.assertEqual(moved.returncode, 0, moved.stderr)
        self.assertEqual(json.loads(moved.stdout.split(" ", 2)[2]),
                         {"stage": 2, "work": ".bstack/wax", "checkout": str(self.cwd)})
        self.assertIn("do not go backward", self.stage("1", "--work", ".bstack/wax").stderr)
        self.say("system", parent=None, subtype="compact_boundary", logicalParentUuid=self.parent)
        self.say("user", "A synthetic summary", isCompactSummary=True)
        design = self.say("assistant", [{"type": "text", "text": "설계 제안"}])
        self.hook("PreCompact")
        self.advance(3)
        later = [self.say("user", "구현을 맡기자."), self.say("assistant", "구현을 맡깁니다")]
        self.hook("Stop")
        rows = self.rows()
        self.assertTrue(self.log.read_bytes().startswith(first))
        self.assertEqual([row["seq"] for row in rows], list(range(1, len(rows) + 1)))
        self.assertEqual([(row["id"], row["stage"]) for row in self.messages()],
                         [(prompt, 1), (proposal, 1), (question, 1), (answer, 1), (design, 2),
                          (later[0], 3), (later[1], 3)])
        self.assertEqual([row["stage"] for row in rows if row.get("type") == "stage"], [1, 2, 3])

        self.advance("end")
        self.say("user", "After closing")
        self.assertIn("already closed", self.stage("1", "--work", ".bstack/wax").stderr)
        self.hook("Stop")
        self.assertNotIn("After closing", self.log.read_text(encoding="utf-8"))

    def test_broken_transcript_keeps_the_log_and_rewound_dialogue_is_not_reused(self):
        self.feature_repo()
        prompt = self.say("user", "<command-message>blite:blite-mode</command-message>\n"
                                  "<command-name>/blite:blite-mode</command-name>\n"
                                  "<command-args>Make the feature</command-args>")
        self.say("user", "<command-message>context</command-message>\n<command-name>/context</command-name>")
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
        self.assertEqual(self.messages()[0]["parts"], [{"type": "text", "text": "Make the feature"}])
        self.parent = proposal  # The user rewinds to before the approval and answers differently.
        changed = self.say("user", "Make it B instead")
        self.refused(self.flow("plan-review", "ask", first.run), "since rewound; start a new plan review")
        fresh = self.review("prd")
        self.assertEqual(self.received(fresh), [prompt, proposal, changed])

    def test_plan_review_delivers_the_current_stage_after_the_cursor(self):
        prd, design = self.feature_repo()
        prompt = self.say("user", "제품 요구사항")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        proposal = self.say("assistant", "Stage 1 proposal")
        approval = self.say("user", "동의합니다.")
        (self.cwd / prd).write_text("Uncommitted PRD draft\n", encoding="utf-8")
        head = self.git("rev-parse", "HEAD")

        first = self.review("prd")  # No Stop hook ran after the approval, and the draft is not committed.
        brief = self.brief(first)
        self.assertIn(f"Candidate: {self.cwd / prd}\n", brief)
        self.assertNotIn("Requirements:", brief)
        self.assertEqual(self.received(first), [prompt, proposal, approval])
        self.assertEqual(first.verdict, "EVIDENCE: nothing missed")  # The reviewer's answer, as written.
        direct = self.call("ask", first.run, "--message", "unrecorded input")
        self.assertEqual(direct.returncode, 2)
        self.assertIn("takes input only from the tool that started it", direct.stderr)
        self.assertEqual(self.call("steer", first.run, "--message", "x").returncode, 4)

        repeat = self.review("ask", first.run)
        self.assertEqual(self.received(repeat), [])
        self.assertIn("previously supplied in this reviewer session", self.brief(repeat))
        followup = self.say("user", "새 변경을 승인합니다.")
        failed = self.review("ask", first.run, mode="fail", code=1)
        self.assertEqual(failed.verdict, f"blite-flow: plan review {failed.run} ended without an answer")
        self.assertEqual(self.received(self.review("ask", first.run)), [followup])
        background = self.say("user", "백그라운드 검수 근거")
        running = self.start_review("ask", first.run)
        self.refused(self.flow("plan-review", "ask", first.run), "running turn")
        self.assertEqual(self.finish(running).returncode, 0)
        self.assertEqual(self.received(running), [background])
        self.assertEqual(self.received(self.review("ask", running.run)), [])
        orphan = self.start_review("ask", first.run)
        orphan.kill()  # The lead's waiting call dies; the reviewer keeps going.
        orphan.communicate()
        self.gate.touch()
        self.assertEqual(self.call("wait", orphan.run, "--timeout", "4").returncode, 0)
        self.gate.unlink()
        self.assertEqual(self.received(self.review("ask", orphan.run)), [])
        replacement = self.review("prd")
        self.assertEqual(self.received(replacement), [prompt, proposal, approval, followup, background])

        self.advance(2)
        design_rows = [self.say("assistant", "설계와 검증 제안"), self.say("user", "설계와 검증 제안 승인")]
        self.refused(self.flow("plan-review", "design", first.run), "takes no ID")
        design_review = self.review("design", edits={design: "Corrected design\n"})
        self.assertIn(f"Candidate: {self.cwd / design}\nRequirements: {self.cwd / prd}\n",
                      self.brief(design_review))
        self.assertEqual(self.received(design_review), design_rows)
        # The reviewer's correction stays in the checkout; nothing is committed for it.
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((self.cwd / design).read_text(encoding="utf-8"), "Corrected design\n")
        self.assertEqual(self.received(self.review("ask", first.run)), design_rows)

        self.advance(3)
        impl = self.implement()  # Implementation starts without plan review pins.
        implementation = self.worker_input(impl)["brief"]
        self.assertNotIn("Approved plan documents", implementation)
        self.assertNotIn("```jsonl", implementation)

        self.advance(4)
        (self.cwd / ".bstack" / "archive").mkdir()
        self.git("mv", ".bstack/feature", ".bstack/archive/feature")
        archived = self.review("ask", first.run)
        self.assertIn(f"Candidate: {self.cwd / '.bstack/archive/feature/index.md'}\n", self.brief(archived))


if __name__ == "__main__":
    unittest.main()
