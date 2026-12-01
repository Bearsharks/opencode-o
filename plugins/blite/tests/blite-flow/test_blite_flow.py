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

    def implement(self, *args, role="impl", error=None):
        existing = set(self.root.glob("*")) if self.root.exists() else set()
        proc = self.call(*(args or ("run", "--role", role)), "--message", "implement")
        if error is None:
            return self.run_id(proc)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(error, proc.stderr)
        self.assertEqual(set(self.root.glob("*")) if self.root.exists() else set(), existing)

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
        self.assertIn("stage 2 needs approved plan documents: .bstack/wax/index.md: no plan review",
                      self.stage("2").stderr)
        prd = self.review("prd", answer="Looks complete to me.", code=1)
        self.assertEqual(prd.verdict, "blite-flow: not approved: the answer does not start with "
                                      "STATUS: done or STATUS: blocked")
        self.assertIn("did not approve: the answer does not start", self.stage("2").stderr)
        retry = self.review("ask", prd.run)
        self.assertIn("Result format: start your answer with `STATUS: done`", self.brief(retry))
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(retry.verdict, f"blite-flow: approved {head}:.bstack/wax/index.md")
        moved = self.stage("2", "--work", ".bstack/wax")
        self.assertEqual(moved.returncode, 0, moved.stderr)
        self.assertEqual(json.loads(moved.stdout.split(" ", 2)[2])["approved"],
                         {"prd": f"{head}:.bstack/wax/index.md"})
        self.assertIn("do not go backward", self.stage("1", "--work", ".bstack/wax").stderr)
        self.say("system", parent=None, subtype="compact_boundary", logicalParentUuid=self.parent)
        self.say("user", "A synthetic summary", isCompactSummary=True)
        design = self.say("assistant", [{"type": "text", "text": "설계 제안"}])
        self.hook("PreCompact")
        self.assertIn("stage 3 needs approved plan documents: .bstack/wax/design.md: no plan review",
                      self.stage("3").stderr)
        self.review("design")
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

        # A review recorded before blite-flow settled reviews asks again but keeps its delivery cursor.
        path = self.plugin / "state" / "flow" / "reviews" / f"{fresh.run}.json"
        legacy = json.loads(path.read_text())
        for key in ("baseline", "outcome", "reason", "approved", "answered"):
            legacy.pop(key)
        path.write_text(json.dumps(legacy))
        self.assertIn("predates reviews that blite-flow settles", self.stage("2").stderr)
        again = self.review("ask", fresh.run)
        self.assertEqual(self.received(again), [])
        self.assertIn("blite-flow: approved", again.verdict)

    def test_plan_review_pins_head_and_delivers_the_current_stage_after_the_cursor(self):
        prd, design = self.feature_repo()
        sha = self.git("rev-parse", "HEAD")
        prompt = self.say("user", "제품 요구사항")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        proposal = self.say("assistant", "Stage 1 proposal")
        approval = self.say("user", "동의합니다.")
        self.refused(self.flow("plan-review", "design"), "no plan review; run blite-flow plan-review prd")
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
        self.assertEqual(first.verdict, f"blite-flow: approved {sha}:{prd}")
        direct = self.call("ask", first.run, "--message", "unrecorded input")
        self.assertEqual(direct.returncode, 2)
        self.assertIn("takes input only from the tool that started it", direct.stderr)
        self.assertEqual(self.call("steer", first.run, "--message", "x").returncode, 4)

        repeat = self.review("ask", first.run)
        self.assertEqual(self.received(repeat), [])
        self.assertNotIn("Result format", self.brief(repeat))
        self.assertIn("previously supplied in this reviewer session", self.brief(repeat))
        followup = self.say("user", "새 변경을 승인합니다.")
        failed = self.review("ask", first.run, mode="fail", code=1)
        self.assertIn("not approved: the reviewer run ended failed", failed.verdict)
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
        self.assertEqual(self.received(self.review("ask", orphan.run)), [])  # The next call settles it.
        replacement = self.review("prd")
        self.assertEqual(self.received(replacement), [prompt, proposal, approval, followup, background])

        self.advance(2)
        design_rows = [self.say("assistant", "설계와 검증 제안"), self.say("user", "설계와 검증 제안 승인")]
        self.refused(self.flow("plan-review", "design", first.run), "takes no ID")
        design_review = self.review("design")
        self.assertEqual(self.received(design_review), design_rows)
        self.assertIn(f"Approved requirements: {sha}:{prd}\n", self.brief(design_review))

        newer = self.commit(prd, "Revised requirements\n")
        self.refused(self.flow("plan-review", "ask", design_review.run), "differs from the approved version")
        amendment = self.review("ask", first.run)
        self.assertIn(f"Candidate: {newer}:{prd}\n", self.brief(amendment))
        self.assertIn(f"Previous approved version: {sha}:{prd}\n", self.brief(amendment))
        self.assertEqual(self.received(amendment), design_rows)
        self.implement(error="implementation starts at stage 3")
        self.assertIn("review it against the current approved requirements", self.stage("3").stderr)
        refreshed = self.review("ask", design_review.run)
        self.assertIn(f"Approved requirements: {newer}:{prd}\n", self.brief(refreshed))
        self.assertEqual(self.received(refreshed), [])
        self.advance(3)
        impl = self.implement()
        implementation = self.worker_input(impl)["brief"]
        self.assertIn(f"`{design}`: `{newer}:{design}`", implementation)
        self.assertIn(f"`{prd}`: `{newer}:{prd}`", implementation)
        self.assertNotIn("```jsonl", implementation)
        self.assertEqual(self.status(impl)["guard"], {"work": ".bstack/feature", "checkout": str(self.cwd)})
        self.implement(role="hard")
        self.implement("ask", impl)

        changed = self.commit(design, "Changed threshold\n")
        self.implement(error="design.md differs from the approved version")
        manual = self.call("run", "--role", "feature-review", "--message", f"Candidate: {changed}:{design}")
        self.run_id(manual)
        self.implement(error="design.md differs from the approved version")
        self.implement("ask", impl, error="design.md differs from the approved version")
        self.say("user", "임계값 변경을 승인합니다.")
        self.review("ask", design_review.run)
        self.implement("ask", impl)

    def test_gate_is_bound_to_the_feature_checkout_and_survives_archival(self):
        prd, design = self.feature_repo()
        self.say("user", "Build it")
        self.assertEqual(self.stage("1", "--work", ".bstack/feature").returncode, 0)
        self.say("assistant", "PRD proposal")
        draft = self.git("rev-parse", "HEAD")
        corrected = self.review("prd", edits={prd: "Corrected PRD\n"})
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(corrected.verdict, f"blite-flow: approved {head}:{prd}")
        self.assertEqual(self.git("rev-parse", "HEAD~1"), draft)
        self.assertEqual(self.git("diff", "--name-only", draft, head), prd)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.advance(2)
        self.say("assistant", "Design proposal")

        moved = self.start_review("design")
        self.commit("notes.md", "Lead wrote during the review\n")
        self.assertEqual(self.finish(moved).returncode, 1)
        self.assertEqual(moved.verdict, "blite-flow: not approved: HEAD moved during the review")
        self.assertIn("did not approve: HEAD moved", self.stage("3").stderr)
        (self.cwd / "draft notes.txt").write_text("Untracked before the review\n", encoding="utf-8")
        stray = self.review("ask", moved.run, edits={design: "fixed\n", "product.txt": "outside\n"}, code=1)
        self.assertEqual(stray.verdict, "blite-flow: not approved: files other than the candidate "
                                        f"changed during the review: product.txt; the reviewer's edits to {design} "
                                        "are left uncommitted")
        (self.cwd / "product.txt").unlink()
        self.git("restore", "--", design)
        blocked = self.review("ask", moved.run, answer="STATUS: blocked\nEVIDENCE: a row is missing",
                              edits={design: "partly fixed\n"}, code=1)
        self.assertEqual(blocked.verdict, "blite-flow: not approved: the reviewer reported findings; "
                                          f"the reviewer's edits to {design} are left uncommitted")
        self.git("restore", "--", design)
        self.say("user", "Approve the design again")
        self.review("design")
        self.advance(3)
        bound = self.implement()
        self.implement(error="without --worktree", *("run", "--role", "impl", "--worktree"))

        linked = self.base / "linked checkout"
        self.git("worktree", "add", "-q", "--detach", str(linked))
        repo, self.cwd = self.cwd, linked
        self.implement(error="work from its checkout")
        self.implement("ask", bound, error="original checkout")
        self.cwd = repo

        self.advance(4)
        (self.cwd / ".bstack" / "archive").mkdir()
        self.git("mv", ".bstack/feature", ".bstack/archive/feature")
        self.git("commit", "-qm", "archive the bstack folder")
        shipping = self.implement()
        self.assertIn("`.bstack/archive/feature/design.md`", self.worker_input(shipping)["brief"])
        (self.cwd / ".bstack" / "feature").mkdir()
        self.implement(error="expected one bstack folder")
        (self.cwd / ".bstack" / "feature").rmdir()

        for name in ("BLITE_LEAD_SESSION", "BLITE_LEAD_TRANSCRIPT"):
            self.env.pop(name)
        unrelated = self.implement()  # Ordinary work in a session without a feature.
        self.assertNotIn("guard", self.status(unrelated))
        self.implement("ask", bound, error="from the lead session recording its stages")


if __name__ == "__main__":
    unittest.main()
