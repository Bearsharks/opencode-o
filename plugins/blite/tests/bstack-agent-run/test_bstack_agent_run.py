from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import Harness  # noqa: E402


class BstackAgentRunTest(Harness):
    def test_config_table_shows_effective_fast_models_and_preambles(self):
        preamble = self.cwd / "absolute preamble.md"
        preamble.write_text("An absolute preamble")
        self.config.update(
            roles={
                "impl": "test/build#high", "hard": "test/hard",
                "explore": "test/already-fast", "plan-review": "test/plan",
                "feature-review": "claude:opus",
            },
            fast={"test/build": "test/build-fast", "test/original": "test/already-fast"},
            preamble={"common": "instructions/global.md", "impl": "instructions/roles/impl.md",
                      "hard": str(preamble), "plan-review": "instructions/roles/plan-review.md",
                      "feature-review": "instructions/roles/feature-review.md",
                      "explore": None},
        )
        self.write_config()
        self.env["BSTACK_FAST"] = "1"
        proc = self.call("config")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, "")
        lines = proc.stdout.splitlines()
        self.assertEqual(lines[0], f"Config: {self.config_path}")
        self.assertEqual([tuple(cell.strip() for cell in line.split("|")) for line in lines[1:-2]], [
            ("Role", "Default model", "--fast model", "Preamble"),
            ("impl", "test/build#high", "test/build-fast#high",
             str(self.plugin / "instructions" / "roles" / "impl.md")),
            ("hard", "test/hard", "test/hard", str(preamble)),
            ("explore", "test/already-fast", "test/already-fast", "-"),
            ("plan-review", "test/plan", "test/plan",
             str(self.plugin / "instructions" / "roles" / "plan-review.md")),
            ("feature-review", "claude:opus", "claude:opus",
             str(self.plugin / "instructions" / "roles" / "feature-review.md")),
        ])
        self.assertEqual(lines[-2], f"Common preamble: {self.plugin / 'instructions' / 'global.md'}")
        self.assertIn("Checks: OK", lines[-1])
        self.assertFalse(self.root.exists())

    def assert_config_failure(self, message):
        proc = self.call("config")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("Checks: FAILED", proc.stdout)
        self.assertIn(message, proc.stdout)
        return proc

    def test_config_rejects_arguments(self):
        for arg in ("unexpected", "--fast"):
            with self.subTest(arg=arg):
                self.assertEqual(self.call("config", arg).returncode, 2)

    def test_config_reports_all_required_keys(self):
        self.config.pop("cli")
        self.config.pop("roles")
        self.write_config()
        proc = self.assert_config_failure("cli:")
        for role in ("impl", "hard", "explore", "plan-review", "feature-review"):
            with self.subTest(role=role):
                self.assertIn(f"roles.{role}:", proc.stdout)

    def test_config_checks_denied_default_variant_and_fast_models(self):
        self.config.update(
            roles={
                "impl": "test/build#high", "hard": "test/hard#TeRrA",
                "explore": "test/explore", "plan-review": "test/plan",
                "feature-review": "test/TeRrA",
            },
            fast={"test/build": "test/build-fast", "test/terra": "test/terra-fast"},
            deny=["terra", "-FAST#HIGH"],
        )
        self.write_config()
        proc = self.assert_config_failure("roles.impl --fast: denied model: test/build-fast#high")
        for expected in (
            "roles.hard: denied model: test/hard#TeRrA",
            "roles.feature-review: denied model: test/TeRrA",
            "fast['test/terra'] source: denied model: test/terra",
            "fast['test/terra'] target: denied model: test/terra-fast",
        ):
            self.assertIn(expected, proc.stdout)

    def test_config_checks_missing_preamble_and_rejects_directories(self):
        self.config["preamble"] = {"hard": "missing-preamble.md", "explore": "instructions"}
        self.write_config()
        proc = self.assert_config_failure("preamble.hard: not a file:")
        self.assertIn(str(self.plugin / "missing-preamble.md"), proc.stdout)
        self.assertIn(f"preamble.explore: not a file: {self.plugin / 'instructions'}", proc.stdout)

    def test_config_shows_common_preamble_and_reports_missing_file(self):
        del self.config["preamble"]["common"]
        self.write_config()
        proc = self.call("config")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("\nCommon preamble: -\nChecks: OK", proc.stdout)
        self.config["preamble"]["common"] = "missing-common.md"
        self.write_config()
        missing = self.plugin / "missing-common.md"
        proc = self.assert_config_failure(f"- preamble.common: not a file: {missing}")
        self.assertIn(f"\nCommon preamble: {missing}\nChecks: FAILED", proc.stdout)

    def test_config_checks_claude_aliases_independently_of_deny(self):
        self.config["deny"] = []
        self.config["roles"].update(impl="claude:haiku", hard="claude:sonnet", **{"feature-review": "claude:opus"})
        self.write_config()
        self.assertEqual(self.call("config").returncode, 0)
        for alias in ("fable", "claude-sonnet-4-6", "sonnet#high", "Opus", ""):
            with self.subTest(alias=alias):
                self.config["roles"]["feature-review"] = f"claude:{alias}"
                self.write_config()
                self.assert_config_failure(f"roles.feature-review: invalid Claude model 'claude:{alias}'")

    def test_config_handles_unreadable_or_malformed_config(self):
        self.config_path.unlink()
        self.assert_config_failure(str(self.config_path))
        self.config_path.write_text("{", encoding="utf-8")
        self.assert_config_failure("Expecting")
        self.config_path.write_text("[]", encoding="utf-8")
        self.assert_config_failure("expected a JSON object")

    def test_claude_routes_slug_and_records_result_without_changing_stdout(self):
        proc = self.call("run", "--role", "feature-review", "--model", "claude:sonnet", "--message", "go")
        run_id = self.run_id(proc)
        meta = self.status(run_id)
        sid = meta["session_id"]
        self.assertEqual(proc.stdout, f"id={run_id} status=done model=claude:sonnet "
                                      f"session={sid} fast=false\nfake Claude answer")
        allowed_tools = []
        self.assertEqual(self.assert_claude_preamble(run_id, "feature-review", self.claude_input(run_id)), [
            "-p", "--model", "sonnet", "--output-format", "json", "--permission-mode", "auto",
            "--session-id", sid,
        ])
        transcript = self.claude_config / "projects" / "-fake-project" / f"{sid}.jsonl"
        self.assertTrue(transcript.is_file())
        expected = dict(cli=str(self.claude), session_id=sid, result="fake Claude answer",
                        is_error=False, total_cost_usd=0.0123, transcript_path=str(transcript),
                        allowed_tools=allowed_tools, plugin_dir=None)
        self.assertEqual({key: meta[key] for key in expected}, expected)
        artifact = (self.root / run_id / "result.md").read_text()
        self.assertEqual({p.name for p in (self.root / run_id).iterdir()},
                         {"brief.md", "meta.json", "result.md"})
        self.assertTrue(artifact.startswith("fake Claude answer\n"))
        for field in (f'`session_id`: `"{sid}"`', "`is_error`: `false`",
                      "`total_cost_usd`: `0.0123`"):
            self.assertIn(field, artifact)
        self.assertEqual(self.call("result", run_id).stdout, "fake Claude answer\n")

    def test_proxy_coordinator_does_not_reroute_workers(self):
        keys = ["ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL"]
        self.env.update(dict.fromkeys(keys, "fixture"))
        for marker, expected in [("1", []), ("", keys)]:
            self.env["BSTACK_CPA_COORDINATOR"] = marker
            proc = self.call("run", "--role", "feature-review", "--model", "claude:sonnet", "--message", "go")
            self.assertEqual(self.claude_input(self.run_id(proc))["route_env"], expected)

    def test_claude_denies_fable_and_invalid_slug(self):
        for model, reason in (
            ("claude:fable", "denied model"),
            ("claude:claude-FaBLe-6", "denied model"),
            ("provider/fable", "denied model"),
            ("claude:", "expected a model"),
            ("claude:--no-session-persistence", "expected a model"),
        ):
            with self.subTest(model=model):
                proc = self.call("run", "--role", "feature-review", "--model", model, "--message", "go")
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertIn(reason, proc.stderr)
                self.assertFalse(self.root.exists())

    def test_claude_background_worktree_and_large_stdin(self):
        brief = "-첫 줄\r\n" + "🌱" * 80000 + "\n"
        proc = self.call("run", "--role", "impl", "--model", "claude:haiku", "--brief", "-",
                         "--worktree", "--bg", stdin=brief)
        run_id = self.run_id(proc)
        self.assertEqual(self.call("wait", run_id, "--timeout", "4").stdout, "fake Claude answer\n")
        payload = self.claude_input(run_id)
        self.assertEqual(payload["brief"], brief)
        self.assertEqual(self.assert_claude_preamble(run_id, "impl", payload)[-1], "-w")
        meta = self.status(run_id)
        self.assertEqual(Path(meta["transcript_path"]), self.claude_config / "projects" /
                         "-fake-project--claude-worktrees-branch" / f"{meta['session_id']}.jsonl")

    def test_claude_resume_keeps_plugin_and_reads_configured_permission_mode(self):
        plugin = self.cwd / "a local plugin"
        plugin.mkdir()
        self.config["claude"]["permission_mode"] = "plan"
        self.config["claude"]["allowed_tools"] = ["Bash(<plugin-dir>/bin/bstack-agent-run:*)"]
        self.write_config()
        parent = self.run_id(self.call("run", "--role", "hard", "--model", "claude:opus",
                                       "--worktree", "my-tree", "--plugin-dir", plugin.name,
                                       "--message", "start"))
        parent_meta = self.status(parent)
        allowed_tools = [f"Bash('{plugin}/bin/bstack-agent-run':*)"]
        self.assertEqual(parent_meta["allowed_tools"], allowed_tools)
        self.assertEqual(self.assert_claude_preamble(parent, "impl", self.claude_input(parent)), [
            "-p", "--model", "opus", "--output-format", "json", "--permission-mode", "plan",
            "--allowedTools", *allowed_tools,
            "--session-id", parent_meta["session_id"], "--plugin-dir", str(plugin), "-w", "my-tree",
        ])
        child = self.run_id(self.call("ask", parent, "--brief", "-", stdin="second\n"))
        payload = self.claude_input(child)
        self.assertEqual(self.assert_claude_preamble(child, "impl", payload), [
            "-p", "--model", "opus", "--output-format", "json", "--permission-mode", "plan",
            "--allowedTools", *allowed_tools,
            "--resume", parent_meta["session_id"], "--plugin-dir", str(plugin),
        ])
        self.assertEqual(payload["brief"], "second\n")
        child_meta = self.status(child)
        self.assertEqual(child_meta["parent_id"], parent)
        self.assertEqual(child_meta["allowed_tools"], allowed_tools)
        self.assertEqual(child_meta["transcript_path"], parent_meta["transcript_path"])
        self.assertEqual(self.status(parent)["directive_count"], 1)

    def test_claude_allowed_tools_uses_config_and_can_be_empty(self):
        for rules in (["Read", "Bash(git status)"], []):
            with self.subTest(rules=rules):
                self.config["claude"]["allowed_tools"] = rules
                self.write_config()
                run_id = self.run_id(self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                               "--message", "go"))
                meta = json.loads((self.root / run_id / "meta.json").read_bytes())
                self.assertEqual(meta["allowed_tools"], rules)
                self.assertEqual(self.assert_claude_preamble(run_id, "feature-review", self.claude_input(run_id)), [
                    "-p", "--model", "haiku", "--output-format", "json",
                    "--permission-mode", "auto",
                    *(["--allowedTools", *rules] if rules else []),
                    "--session-id", meta["session_id"],
                ])

    def test_claude_allowed_tools_rejects_malformed_config(self):
        for rules in ("Bash", [None], ["  "], ["--permission-mode"]):
            with self.subTest(rules=rules):
                self.config["claude"]["allowed_tools"] = rules
                self.write_config()
                proc = self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                 "--message", "go")
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("invalid claude.allowed_tools", proc.stderr)
                self.assertFalse(self.root.exists())

    def test_claude_allowed_tools_rejects_wildcard_in_plugin_path(self):
        self.config["claude"]["allowed_tools"] = ["Bash(<plugin-dir>/bin/bstack-agent-run:*)"]
        self.write_config()
        proc = self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                         "--plugin-dir", "plugin*", "--message", "go")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("characters unsafe in Claude tool rules", proc.stderr)
        self.assertFalse(self.root.exists())

    def test_plugin_dir_is_rejected_for_opencode(self):
        proc = self.call("run", "--role", "impl", "--message", "go", "--plugin-dir", ".")
        self.assertEqual((proc.returncode, proc.stdout), (2, ""))
        self.assertIn("--plugin-dir is only supported for Claude Code", proc.stderr)
        self.assertFalse(self.root.exists())

    def test_claude_rejects_live_controls_and_interrupt_kills_process(self):
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                       "--message", "go", "--bg", mode="gate"))
        self.addCleanup(self.call, "interrupt", run_id)
        deadline = time.monotonic() + 4
        while not self.claude_ready.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(self.claude_ready.exists(), "fake Claude did not start")
        for kind in ("steer", "queue"):
            proc = self.call(kind, run_id, "--brief", "intentionally-missing")
            self.assertEqual((proc.returncode, proc.stdout), (4, ""))
            self.assertIn(f"Claude Code does not support {kind}; use ask {run_id}", proc.stderr)
        pid = self.status(run_id)["child_pid"]
        self.assertEqual(self.status(run_id)["directive_count"], 0)
        self.assertFalse(self.api_log.exists())
        self.assertEqual(self.call("interrupt", run_id).stdout, f"id={run_id} status=interrupted\n")
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(.01)
        else:
            self.fail("Claude process was not terminated")
        meta = self.status(run_id)
        self.assertEqual((meta["status"], meta["exit_code"]), ("interrupted", 130))
        self.assertNotIn("child_pid", meta)
        while not meta["transcript_path"] and time.monotonic() < deadline:
            time.sleep(.01)
            meta = self.status(run_id)
        self.assertTrue(meta["transcript_path"], "interrupted transcript was not published")
        self.assertTrue(Path(meta["transcript_path"]).is_file())
        self.assertEqual(self.call("wait", run_id, "--timeout", "4").returncode, 0)
        self.assertIn("claude interruption diagnostic", (self.root / run_id / "stderr.log").read_text())

    def test_claude_json_error_and_malformed_output_fail(self):
        for mode, error in (("fail", True), ("malformed", None)):
            with self.subTest(mode=mode):
                proc = self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                 "--message", "go", mode=mode)
                run_id = self.run_id(proc, code=1)
                meta = self.status(run_id)
                self.assertEqual((meta["status"], meta["is_error"]), ("failed", error))
                if error:
                    self.assertEqual(meta["total_cost_usd"], 0.0123)
                    self.assertTrue(proc.stdout.endswith("fake Claude error"))
                else:
                    self.assertNotIn("not JSON", proc.stdout)
                    self.assertIn("bstack-agent-run:", (self.root / run_id / "stderr.log").read_text())

    def test_claude_missing_transcript_is_null_without_success_log(self):
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                       "--message", "go", mode="no-transcript"))
        meta = self.status(run_id)
        self.assertIsNone(meta["transcript_path"])
        self.assertFalse((self.root / run_id / "stderr.log").exists())

    def test_denied_model_is_not_run(self):
        denied = self.call("run", "--role", "impl", "--model", "provider/TeRRa-test",
                           "--message", "do not run")
        self.assertEqual(denied.returncode, 2)
        self.assertEqual(denied.stdout, "")
        self.assertIn("denied model", denied.stderr)
        self.assertFalse(self.root.exists())

    def assert_speed(self, run_id, base, model, fast):
        meta = self.status(run_id)
        self.assertEqual((meta["base_model"], meta["model"]), (base, model))
        self.assertIs(meta["fast"], fast)
        return meta

    def test_fast_uses_explicit_mapping_and_preserves_variant(self):
        for role, override, base, model in (
            ("explore", "openai/gpt-6-luna", "openai/gpt-6-luna", "openai/gpt-6-luna-fast"),
            ("hard", None, "openai/gpt-6.2-astra", "openai/gpt-6.2-astra-fast"),
            ("explore", "openai/gpt-6.2-sol#high",
             "openai/gpt-6.2-sol#high", "openai/gpt-6.2-sol-fast#high"),
        ):
            with self.subTest(role=role, override=override):
                args = ["--model", override] if override else []
                proc = self.call("run", "--role", role, "--fast", "--message", "hello", *args)
                run_id = self.run_id(proc)
                self.assert_speed(run_id, base, model, True)
                self.assertEqual(self.worker_argv(run_id)[:3], ["run", "-m", model])
                self.assertIn(f"model={model} session=ses_fake fast=true\n", proc.stdout)
                status_line = next(line for line in self.call("status").stdout.splitlines()
                                   if line.startswith(f"id={run_id} "))
                self.assertTrue(status_line.endswith(" fast=true"), status_line)

    def test_fast_unmapped_model_warns_and_keeps_original_model(self):
        for model in ("zai-coding-plan/glm-5.4", "other/custom#high", "claude:sonnet"):
            with self.subTest(model=model):
                proc = self.call("run", "--role", "feature-review", "--fast", "--model", model,
                                 "--message", "hello")
                run_id = self.run_id(proc, stderr=(
                    f"bstack-agent-run: warning: no fast mapping for {model!r}; using it unchanged\n"
                ))
                self.assert_speed(run_id, model, model, False)
                if model.startswith("claude:"):
                    argv = self.claude_input(run_id)["argv"]
                    self.assertEqual(argv[:3], ["-p", "--model", "sonnet"])
                    self.assertNotIn("--settings", argv)
                else:
                    self.assertEqual(self.worker_argv(run_id)[:3], ["run", "-m", model])

    def test_fast_is_a_quiet_noop_for_already_fast_models(self):
        for args, model in (
            ([], "openai/gpt-6-luna-fast"),
            (["--model", "openai/gpt-6-luna-fast#high"], "openai/gpt-6-luna-fast#high"),
            (["--model", "openai/gpt-6.2-sol-fast"], "openai/gpt-6.2-sol-fast"),
        ):
            with self.subTest(model=model):
                run_id = self.run_id(self.call("run", "--role", "explore", "--fast",
                                               "--message", "hello", *args))
                self.assert_speed(run_id, model, model, False)
                self.assertEqual(self.worker_argv(run_id)[:3], ["run", "-m", model])

    def test_fast_env_controls_mapping_for_explicit_model(self):
        base, fast = "openai/gpt-6-luna", "openai/gpt-6-luna-fast"
        for env, expected in (("1", fast), ("0", base), ("true", base)):
            with self.subTest(env=env):
                self.env["BSTACK_FAST"] = env
                run_id = self.run_id(self.call("run", "--role", "explore", "--model", base,
                                               "--message", "hello"))
                self.assert_speed(run_id, base, expected, expected != base)
                self.assertEqual(self.worker_argv(run_id)[:3], ["run", "-m", expected])

    def test_fast_denies_original_or_mapped_model_before_launch(self):
        self.config["fast"].update({"provider/safe": "provider/FaBlE", "provider/terra": "provider/safe"})
        self.write_config()
        for base, denied in (("provider/safe#high", "provider/FaBlE#high"),
                             ("provider/terra", "provider/terra")):
            with self.subTest(base=base):
                proc = self.call("run", "--role", "impl", "--fast", "--model", base,
                                 "--message", "do not run", "--bg")
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertEqual(proc.stderr, f"bstack-agent-run: denied model: {denied}\n")
                self.assertFalse(self.root.exists())

    def test_role_resolution_and_foreground_output(self):
        for role, model, template in [
            ("impl", "openai/gpt-6.2-sol", "impl"),
            ("hard", "openai/gpt-6.2-astra", "impl"),
            ("explore", "openai/gpt-6-luna-fast", "explore"),
            ("plan-review", "openai/gpt-6.2-sol", "plan-review"),
            ("feature-review", "openai/gpt-6.2-sol", "feature-review"),
        ]:
            with self.subTest(role=role):
                proc = self.call("run", "--role", role, "--message", "hello", "--title", "My task")
                run_id = self.run_id(proc)
                self.assertEqual(proc.stdout, f"id={run_id} status=done model={model} "
                                              "session=ses_fake fast=false\nfake answer")
                meta = self.status(run_id)
                self.assertEqual((meta["role"], meta["model"], meta["cli"]),
                                 (role, model, str(self.fake)))
                self.assertEqual(meta["export_cmd"], f"'{self.fake}' session export ses_fake")
                self.assertNotIn("allowed_tools", meta)
                self.assertEqual(self.worker_argv(run_id), [
                    "run", "-m", model, "--auto", "--format", "json", "--title", "My task",
                ])
                preamble = self.assert_preamble(run_id, template, meta)
                self.assertEqual(self.worker_input(run_id)["brief"], preamble + "\n\nhello")
                directory = self.root / run_id
                files = {"brief.md", "meta.json", "result.md"}
                self.assertEqual({path.name for path in directory.iterdir()}, files)
                self.assertEqual((directory / "brief.md").read_bytes(), b"hello")
                self.assertEqual((directory / "result.md").read_text(), "fake answer")
        proc = self.call("run", "--role", "feature-review", "--model", "zai-coding-plan/glm-5.4",
                         "--message", "hello", "--worktree=my-review")
        run_id = self.run_id(proc)
        self.assertEqual(self.status(run_id)["model"], "zai-coding-plan/glm-5.4")
        self.assertEqual(self.worker_argv(run_id)[-1], "--worktree=my-review")

    def test_panel_role_is_rejected(self):
        proc = self.call("run", "--role", "panel", "--message", "hello")
        self.assertEqual((proc.returncode, proc.stdout), (2, ""))
        self.assertIn("invalid choice: 'panel'", proc.stderr)
        self.assertFalse(self.root.exists())

    def test_common_preamble_precedes_role_preamble_and_brief(self):
        (self.plugin / "instructions" / "global.md").write_bytes(b"COMMON\n")
        (self.plugin / "instructions" / "roles" / "feature-review.md").write_bytes(b"ROLE\n")
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--message", "brief"))
        meta = self.status(run_id)
        self.assertEqual(self.assert_preamble(run_id, "feature-review", meta), "COMMON\n\n\nROLE\n")
        self.assertEqual(meta["preamble_sha256"], hashlib.sha256(b"COMMON\n\n\nROLE\n").hexdigest())
        self.assertEqual(self.worker_input(run_id)["brief"], "COMMON\n\n\nROLE\n\n\nbrief")

    def test_unmapped_role_still_gets_common_preamble_on_both_backends(self):
        del self.config["preamble"]["feature-review"]
        self.write_config()
        common = (self.plugin / "instructions" / "global.md").read_text(encoding="utf-8")
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--message", "go"))
        self.assertEqual(self.assert_preamble(run_id, None), common)
        self.assertEqual(self.worker_input(run_id)["brief"], common + "\n\ngo")
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--model", "claude:haiku",
                                       "--message", "go"))
        payload = self.claude_input(run_id)
        self.assert_claude_preamble(run_id, None, payload)
        self.assertEqual((payload["preamble"], payload["brief"]), (common, "go"))

    def test_review_uses_configured_model_and_fast_mapping(self):
        self.config["roles"]["feature-review"] = "test/review#high"
        self.config["fast"]["test/review"] = "test/review-fast"
        self.write_config()
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--fast", "--message", "review this"))
        self.assertIn("-review-", run_id)
        self.assert_speed(run_id, "test/review#high", "test/review-fast#high", True)
        self.assertEqual(self.worker_argv(run_id)[2], "test/review-fast#high")
        self.assertEqual(self.call("result", run_id).stdout, "fake answer\n")

    def test_no_preamble_marker_is_exact_and_not_sent_to_either_backend(self):
        text = "Custom review 🌱\r\n"
        file = self.cwd / "review brief.md"
        file.write_bytes(("NO-PREAMBLE\r\n" + text).encode("utf-8"))
        for model in ("provider/custom", "claude:haiku"):
            with self.subTest(model=model):
                run_id = self.run_id(self.call("run", "--role", "impl", "--model", model,
                                               "--brief", str(file)))
                self.assert_preamble(run_id, None, common=False)
                read_input = self.claude_input if model.startswith("claude:") else self.worker_input
                payload = read_input(run_id)
                self.assertNotIn("--append-system-prompt", payload["argv"])
                self.assertEqual(payload["brief"], text)
                self.assertEqual((self.root / run_id / "brief.md").read_bytes(), file.read_bytes())
        for brief in ("NO-PREAMBLE \ntext", "\nNO-PREAMBLE\ntext", "NO-PREAMBLE extra\ntext"):
            with self.subTest(brief=brief):
                run_id = self.run_id(self.call("run", "--role", "explore", "--message", brief))
                preamble = self.assert_preamble(run_id, "explore")
                self.assertEqual(self.worker_input(run_id)["brief"], preamble + "\n\n" + brief)

    def test_preamble_mapping_can_override_or_omit_a_role(self):
        self.config["preamble"]["impl"] = self.config["preamble"]["explore"]
        del self.config["preamble"]["hard"]
        self.write_config()
        for role, template in (("impl", "explore"), ("hard", None)):
            with self.subTest(role=role):
                run_id = self.run_id(self.call("run", "--role", role, "--message", "go"))
                preamble = self.assert_preamble(run_id, template)
                self.assertEqual(self.worker_input(run_id)["brief"], preamble + "\n\ngo")

    def test_ask_can_opt_out_without_changing_parent_or_directive(self):
        parent = self.run_id(self.call("run", "--role", "explore", "--message", "start"))
        brief = "NO-PREAMBLE\ncustom follow-up"
        child = self.run_id(self.call("ask", parent, "--brief", "-", stdin=brief))
        self.assert_preamble(child, None, common=False)
        self.assert_preamble(parent, "explore")
        self.assertEqual(self.worker_input(child)["brief"], "custom follow-up")
        self.assertIn(brief, self.call("brief-bundle", parent).stdout)

    def test_truncation_only_applies_to_foreground_run(self):
        proc = self.call("run", "--role", "impl", "--message", "large response", mode="long")
        run_id = self.run_id(proc)
        path = self.root / run_id / "result.md"
        self.assertEqual(proc.stdout.split("\n", 1)[1],
                         "🍀" * 6000 + f"\n…(truncated, use bstack-agent-run result {run_id})\n")
        self.assertEqual(path.read_text(encoding="utf-8"), "🍀" * 6100)
        self.assertEqual(self.call("result", run_id).stdout, "🍀" * 6100 + "\n")

    def test_background_running_result_wait_and_status(self):
        proc = self.call("run", "--role", "explore", "--worktree", "--brief", "-", "--bg",
                         stdin="brief from stdin\n", mode="gate")
        run_id = self.run_id(proc)

        def release_worker():
            self.gate.touch()
            self.call("wait", run_id, "--timeout", "4")

        self.addCleanup(release_worker)
        self.assertEqual(proc.stdout, f"id={run_id}\n")
        self.await_session(run_id)
        meta = self.status(run_id)
        self.assertEqual(meta["status"], "running")
        self.assertIsNone(meta["ended_at"])
        self.assertEqual({p.name for p in (self.root / run_id).iterdir()},
                         {"brief.md", "meta.json"})
        for command in [("result", run_id), ("wait", run_id, "--timeout", "0")]:
            running = self.call(*command)
            self.assertEqual((running.returncode, running.stdout, running.stderr),
                             (3, "status=running\n", ""))

        self.gate.touch()
        done = self.call("wait", run_id, "--timeout", "4")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "fake answer\n", ""))
        meta = self.status(run_id)
        self.assertEqual((meta["status"], meta["exit_code"], meta["session_id"]),
                         ("done", 0, "ses_fake"))
        self.assertIsNotNone(meta["ended_at"])
        self.assertEqual(self.worker_argv(run_id)[-1], "--worktree")
        self.assertEqual(self.worker_input(run_id)["brief"],
                         self.assert_preamble(run_id, "explore", meta) + "\n\nbrief from stdin\n")
        self.assertEqual((self.root / run_id / "brief.md").read_bytes(), b"brief from stdin\n")
        self.assertRegex(self.call("status").stdout,
                         rf'^id={run_id} status=done model=openai/gpt-6-luna-fast '
                         r'title="bstack explore" elapsed=\d+s fast=false\n$')
        self.assert_speed(run_id, "openai/gpt-6-luna-fast", "openai/gpt-6-luna-fast", False)

    def test_answer_also_ends_at_a_final_step_finish(self):
        run_id = self.run_id(self.call("run", "--role", "impl", "--message", "start", mode="final-finish"))
        self.assertEqual(self.call("result", run_id).stdout, "fake answer\n")

    def test_ask_uses_parent_session_model_and_role(self):
        parent = self.run_id(self.call("run", "--role", "hard", "--model", "provider/custom",
                                       "--message", "start"))
        brief = self.cwd / "follow up.md"
        brief.write_bytes(b"follow up\r\n")
        child = self.run_id(self.call("ask", parent, "--brief", str(brief), mode="multipart"))
        self.assertNotEqual(parent, child)
        meta = self.status(child)
        self.assertEqual((meta["parent_id"], meta["role"], meta["model"], meta["session_id"]),
                         (parent, "hard", "provider/custom", "ses_fake"))
        self.assertEqual(self.worker_argv(child)[:5], ["run", "-s", "ses_fake", "-m", "provider/custom"])
        self.assertEqual(self.worker_input(child)["brief"],
                         self.assert_preamble(child, "impl", meta) + "\n\nfollow up\r\n")
        self.assertEqual((self.root / child / "brief.md").read_bytes(), b"follow up\r\n")
        self.assertEqual(self.call("result", child).stdout, "fake answer\n\nsecond part\n")
        self.assertEqual(self.status(parent)["directive_count"], 1)
        self.assertEqual(self.status(child)["directive_count"], 0)
        directives = json.loads((self.root / parent / "meta.json").read_bytes())["directives"]
        self.assertEqual(directives[0]["run_id"], child)
        self.assertNotIn("text", directives[0])

    def test_ask_compact_compacts_and_waits_before_sending(self):
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "start"))
        child = self.run_id(self.call("ask", parent, "--compact", "--message", "rework"))
        self.assertEqual([call["argv"][1:4] for call in self.api_calls()],
                         [["session.compact", "--param", "sessionID=ses_fake"],
                          ["experimental.session.wait", "--param", "sessionID=ses_fake"]])
        self.assertEqual(self.worker_argv(child)[:3], ["run", "-s", "ses_fake"])
        self.assertEqual(self.call("result", child).stdout, "fake answer\n")

    def test_ask_compact_failure_does_not_send_message(self):
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "start"))
        proc = self.call("ask", parent, "--compact", "--message", "rework", mode="api-fail")
        child = self.run_id(proc, code=1)
        self.assertEqual(self.status(child)["status"], "failed")
        self.assertFalse(proc.input_record.exists())

    def test_ask_compact_claude_compacts_session_before_sending(self):
        plugin = self.cwd / "a local plugin"
        plugin.mkdir()
        parent = self.run_id(self.call("run", "--role", "feature-review", "--model", "claude:opus",
                                       "--plugin-dir", plugin.name, "--message", "start"))
        parent_meta = self.status(parent)
        sid = parent_meta["session_id"]
        child = self.run_id(self.call("ask", parent, "--compact", "--message", "rework"))
        calls = self.api_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["argv"], [
            "-p", "--model", "opus", "--output-format", "json", "--plugin-dir", str(plugin),
            "--resume", sid, "/compact"])
        self.assertEqual(calls[0]["cwd"], parent_meta["cwd"])
        self.assertEqual(calls[0]["stdin"], "")
        argv = self.claude_input(child)["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], sid)
        entries = [json.loads(line) for line in
                   Path(parent_meta["transcript_path"]).read_text().splitlines()]
        self.assertEqual([entry.get("subtype") for entry in entries],
                         [None, "compact_boundary", None])
        self.assertTrue(entries[-1]["message"].startswith("rework"))
        child_meta = self.status(child)
        self.assertEqual((child_meta["status"], child_meta["exit_code"]), ("done", 0))
        self.assertEqual(child_meta["transcript_path"], parent_meta["transcript_path"])
        self.assertTrue(self.call("result", child).stdout.startswith("fake Claude answer"))

    def test_ask_compact_claude_failure_does_not_send_message(self):
        for mode, reason in (("compact-no-boundary", "no compact_boundary added"),
                             ("compact-error", "unexpected JSON result")):
            with self.subTest(mode=mode):
                self.api_log.unlink(missing_ok=True)
                parent = self.run_id(self.call("run", "--role", "feature-review", "--model",
                                               "claude:haiku", "--message", "start"))
                transcript = Path(self.status(parent)["transcript_path"])
                lines = transcript.read_text().splitlines()
                proc = self.call("ask", parent, "--compact", "--message", "rework", mode=mode)
                child = self.run_id(proc, code=1)
                self.assertEqual(self.status(child)["status"], "failed")
                self.assertFalse(proc.input_record.exists())
                self.assertEqual([call["argv"][-1] for call in self.api_calls()], ["/compact"])
                after = transcript.read_text().splitlines()
                self.assertEqual(after[:len(lines)], lines)
                self.assertNotIn("rework", "".join(after[len(lines):]))
                self.assertIn(f"Claude Code compaction failed: {reason}",
                              (self.root / child / "stderr.log").read_text())

    def test_ask_compact_codex_compacts_with_worker_settings_before_resuming(self):
        self.config["roles"]["impl"] = "codex:gpt-test#high"
        self.config["codex"] = {"config": ['mcp_servers.x.command="x"']}
        self.write_config()
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "start"))
        child = self.run_id(self.call("ask", parent, "--compact", "--message", "rework"))
        calls = self.api_calls()
        self.assertEqual(calls[0]["argv"], [
            "app-server", "-c", 'model="gpt-test"', "-c", 'mcp_servers.x.command="x"',
            "-c", 'model_reasoning_effort="high"'])
        self.assertEqual([call["method"] for call in calls[1:]],
                         ["initialize", "initialized", "thread/resume", "thread/compact/start"])
        self.assertEqual(calls[3]["params"], {"threadId": "thr_fake", "excludeTurns": True})
        self.assertEqual(self.worker_argv(child)[:3], ["exec", "resume", "thr_fake"])
        self.assertEqual(self.call("result", child).stdout, "fake codex answer\n")

    def test_ask_compact_codex_failure_does_not_send_message(self):
        self.config["roles"]["impl"] = "codex:gpt-test"
        self.write_config()
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "start"))
        proc = self.call("ask", parent, "--compact", "--message", "rework", mode="api-fail")
        child = self.run_id(proc, code=1)
        self.assertEqual(self.status(child)["status"], "failed")
        self.assertFalse(proc.input_record.exists())

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_two_reviewers_resume_in_single_repinned_checkout(self):
        writer, review = self.cwd, self.base / "review"

        def git(*args, cwd=writer):
            return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()

        def commit():
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
                "commit", "-qm", "candidate", "--allow-empty")
            return git("rev-parse", "HEAD")

        git("init", "-q")
        git("worktree", "add", "--quiet", "--detach", str(review), commit())
        self.cwd = review
        parents = {}
        for lane in ("structure", "behavior"):
            self.env["FAKE_NEW_SESSION"] = "ses_" + lane
            parents[lane] = self.run_id(self.call("run", "--role", "feature-review", "--message", lane))

        new_head = commit()
        git("switch", "--quiet", "--detach", new_head, cwd=review)
        for lane, parent in parents.items():
            child = self.run_id(self.call("ask", parent, "--message", new_head))
            self.assertEqual(self.status(child)["parent_id"], parent)
            self.assertEqual(self.worker_argv(child)[:3], ["run", "-s", "ses_" + lane])
            for run in (parent, child):
                self.assertNotIn("--worktree", self.worker_argv(run))
                self.assertEqual(self.worker_input(run)["cwd"], str(review))
        self.assertEqual(git("rev-parse", "HEAD", cwd=review), new_head)
        self.assertEqual(sum(line.startswith("worktree ") for line in
                             git("worktree", "list", "--porcelain").splitlines()), 2)

    def test_killed_foreground_ask_is_orphaned_even_during_new_ask(self):
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "start"))
        fixture = self.fixtures / "abandoned.json"
        with subprocess.Popen(
            [str(self.bstack), "ask", parent, "--message", "abandoned"],
            cwd=self.cwd, env=dict(self.env, FAKE_MODE="gate", FAKE_INPUT_RECORD=str(fixture)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as launcher:
            try:
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    paths = [p for p in self.root.glob("*/meta.json") if p.parent.name != parent]
                    if paths and fixture.is_file():
                        break
                    time.sleep(.01)
                else:
                    self.fail("foreground ask did not start its backend")
                record = paths[0]
                abandoned = record.parent.name
                self.await_session(abandoned)
                running = self.status(abandoned)
                self.assertEqual(running["status"], "running")
                self.assertNotIn("child_pid", running)  # OpenCode regression.
                launcher.kill()
                launcher.communicate(timeout=4)
                original = record.read_bytes()
                self.assertEqual(json.loads(original)["status"], "running")

                # Start another ask on the abandoned ask's own session.
                next_run = self.run_id(self.call("ask", abandoned, "--message", "continue",
                                                "--bg", mode="gate"))
                self.addCleanup(self.release_worker, next_run)
                current = self.status(next_run)
                self.assertEqual((current["status"], current["session_id"]), ("running", "ses_fake"))
                stale = self.status(abandoned)
                self.assertEqual((stale["status"], stale["exit_code"]), ("orphaned", None))
                self.assertIn(f"id={abandoned} status=orphaned ", self.call("status").stdout)
                for command in ("result", "wait"):
                    proc = self.call(command, abandoned)
                    self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                     (3, "status=orphaned\n", ""))
                self.assertEqual(self.call("interrupt", abandoned).returncode, 4)
                self.assertFalse(self.api_log.exists())
                updated = json.loads(record.read_bytes())
                self.assertEqual(updated.pop("directives")[0]["run_id"], next_run)
                self.assertEqual(updated, json.loads(original))
                completed = self.release_worker(next_run)
                self.assertEqual((completed.returncode, completed.stdout), (0, "fake answer\n"))
                self.assertEqual(self.status(next_run)["status"], "done")
                self.assertEqual(self.status(abandoned)["status"], "orphaned")
            finally:
                self.gate.touch()
                if launcher.poll() is None:
                    launcher.kill()
                    launcher.communicate(timeout=4)

    def test_legacy_running_record_without_owner_does_not_wait_forever(self):
        run_id = self.run_id(self.call("run", "--role", "explore", "--message", "legacy"))
        record = self.root / run_id / "meta.json"
        meta = json.loads(record.read_bytes())
        del meta["launcher_lock"]
        meta.update(status="running", exit_code=None, ended_at=None)
        original = json.dumps(meta).encode()
        record.write_bytes(original)
        value = self.status(run_id)
        self.assertEqual((value["status"], value["exit_code"]), ("orphaned", None))
        proc = self.call("wait", run_id)
        self.assertEqual((proc.returncode, proc.stdout), (3, "status=orphaned\n"))
        self.assertEqual(record.read_bytes(), original)

    def test_legacy_claude_supervisor_lock_still_proves_ownership(self):
        run_id = self.run_id(self.call("run", "--role", "impl", "--model", "claude:haiku",
                                       "--message", "legacy"))
        directory = self.root / run_id
        record = directory / "meta.json"
        meta = json.loads(record.read_bytes())
        del meta["launcher_lock"]
        meta.update(status="running", exit_code=None, ended_at=None)
        record.write_text(json.dumps(meta), encoding="utf-8")
        with (directory / "raw.jsonl").open("xb") as owner:
            fcntl.flock(owner, fcntl.LOCK_EX)
            self.assertEqual(self.status(run_id)["status"], "running")
        self.assertEqual(self.status(run_id)["status"], "orphaned")

    def test_ask_inherits_parent_speed_unless_fast_is_requested(self):
        base = "openai/gpt-6.2-sol#high"
        fast = "openai/gpt-6.2-sol-fast#high"
        parent = self.run_id(self.call("run", "--role", "impl", "--model", base,
                                       "--message", "start"))
        self.env["BSTACK_FAST"] = "1"
        normal = self.run_id(self.call("ask", parent, "--message", "same model"))
        self.assert_speed(normal, base, base, False)
        switched = self.run_id(self.call("ask", parent, "--fast", "--message", "go fast"))
        self.assert_speed(switched, base, fast, True)
        self.assertEqual(self.worker_argv(switched)[:5], ["run", "-s", "ses_fake", "-m", fast])
        self.assert_speed(parent, base, base, False)
        self.env.pop("BSTACK_FAST")
        for options in ([], ["--fast"]):
            inherited = self.run_id(self.call("ask", switched, "--message", "keep fast", *options))
            self.assert_speed(inherited, base, fast, True)
            self.assertEqual(self.worker_argv(inherited)[:5], ["run", "-s", "ses_fake", "-m", fast])

    def test_ask_keeps_explore_default_with_or_without_fast_flag(self):
        model = "openai/gpt-6-luna-fast"
        parent = self.run_id(self.call("run", "--role", "explore", "--message", "start"))
        for options in ([], ["--fast"]):
            with self.subTest(options=options):
                child = self.run_id(self.call("ask", parent, "--message", "continue", *options))
                self.assert_speed(child, model, model, False)
                self.assertEqual(self.worker_argv(child)[:5], ["run", "-s", "ses_fake", "-m", model])

    def test_steer_and_queue_use_original_cli_and_send_exact_payloads(self):
        run_id = self.gated_run()
        self.env["BSTACK_CLI"] = str(self.cwd / "missing CLI")
        text = '첫 지시 "quoted"\n🌱'
        for kind, body in [("steer", text), ("queue", "second\r\nline\n")]:
            proc = self.call(kind, run_id, "--brief", "-", stdin=body)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                             (0, f"id={run_id} delivery={kind} message_id=msg_fake\n", ""))
        calls = self.api_calls()
        self.assertEqual(len(calls), 2)
        saved = json.loads((self.root / run_id / "meta.json").read_bytes())["directives"]
        for index, (call, kind, body) in enumerate(zip(
                calls, ("steer", "queue"), (text, "second\r\nline\n")), 1):
            self.assertEqual(call["cwd"], str(self.cwd))
            argv = call["argv"]
            self.assertEqual(argv[:-1], ["api", "session.prompt", "--param", "sessionID=ses_fake", "-d"])
            self.assertEqual(json.loads(argv[-1]), {"text": body, "delivery": kind})
            record = saved[index - 1]
            self.assertEqual((record["kind"], record["text"]), (kind, body))
            self.assertRegex(record["time"], r"^\d{4}-\d\d-\d\dT.+\+00:00$")
        self.assertEqual(self.status(run_id)["directive_count"], 2)
        self.assertNotIn("directives", self.status(run_id))

    def test_completed_run_refuses_steer_and_queue(self):
        run_id = self.run_id(self.call("run", "--role", "explore", "--message", "start"))
        for kind in ("steer", "queue"):
            proc = self.call(kind, run_id, "--message", "too late")
            self.assertEqual((proc.returncode, proc.stdout), (4, ""))
            self.assertIn(f"use ask {run_id}", proc.stderr)
        self.assertFalse(self.api_log.exists())
        self.assertEqual(self.status(run_id)["directive_count"], 0)

    def test_api_failure_does_not_record_directive_or_interrupt(self):
        run_id = self.gated_run()
        failed = self.call("steer", run_id, "--message", "not sent", mode="api-fail")
        self.assertEqual(failed.returncode, 2)
        self.assertIn("fake API error", failed.stderr)
        failed = self.call("interrupt", run_id, mode="not-interrupted")
        self.assertEqual(failed.returncode, 2)
        self.assertIn("was not interrupted", failed.stderr)
        meta = self.status(run_id)
        self.assertEqual((meta["status"], meta["directive_count"]), ("running", 0))

    def test_interrupt_status_survives_worker_exit(self):
        with subprocess.Popen(
            [str(self.bstack), "run", "--role", "explore", "--message", "start"], cwd=self.cwd,
            env=dict(self.env, FAKE_MODE="gate"), stdout=subprocess.PIPE, text=True,
        ) as worker:
            try:
                deadline = time.monotonic() + 4
                paths = []
                while not paths and time.monotonic() < deadline:
                    paths = list(self.root.glob("*/meta.json"))
                    if not paths:
                        time.sleep(.01)
                self.assertEqual(len(paths), 1)
                run_id = paths[0].parent.name
                self.await_session(run_id)
                proc = self.call("interrupt", run_id)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                 (0, f"id={run_id} status=interrupted\n", ""))
                self.assertEqual(self.api_calls()[0]["argv"],
                                 ["api", "session.interrupt", "--param", "sessionID=ses_fake"])
                stdout, _ = worker.communicate(timeout=5)
                self.assertEqual(worker.returncode, 130)
                self.assertIn(" status=interrupted ", stdout)
                meta = self.status(run_id)
                self.assertEqual((meta["status"], meta["exit_code"]), ("interrupted", 130))
                self.assertIsNotNone(meta["ended_at"])
            finally:
                self.gate.touch()

    def test_background_interrupt_records_worker_abort_even_without_api_ack(self):
        run_id = self.run_id(self.call("run", "--role", "feature-review", "--message", "start",
                                       "--bg", mode="abort"))
        self.addCleanup(self.release_worker, run_id)
        self.await_session(run_id)
        path = self.root / run_id / "meta.json"
        self.assertEqual(json.loads(path.read_bytes())["status"], "running")
        ack_gate = self.cwd / "interrupt-ack"
        with subprocess.Popen(
            [str(self.bstack), "interrupt", run_id], cwd=self.cwd,
            env=dict(self.env, FAKE_MODE="lost-interrupt-ack", FAKE_INTERRUPT_ACK_GATE=str(ack_gate)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as control:
            try:
                self.assertEqual(self.call("wait", run_id, "--timeout", "4").returncode, 0)
                self.assertIsNone(control.poll(), "control API must still be waiting for its reply")
                meta = json.loads(path.read_bytes())
                self.assertEqual((meta["status"], meta["exit_code"]), ("interrupted", 130))
                self.assertIsNotNone(meta["ended_at"])
            finally:
                ack_gate.touch()
            _, stderr = control.communicate(timeout=5)
            self.assertEqual(control.returncode, 2)
            self.assertIn("disconnected after sending the interrupt", stderr)

    def test_brief_bundle_keeps_numeric_delivery_order_and_last_answer(self):
        run_id = self.gated_run()
        pending = self.call("brief-bundle", run_id)
        self.assertEqual(pending.returncode, 0, pending.stderr)
        self.assertIn("(No result yet.)", pending.stdout)
        with ThreadPoolExecutor(max_workers=5) as pool:
            for proc in pool.map(lambda i: self.call("queue", run_id, "--message", f"item {i}"),
                                 range(10)):
                self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.release_worker(run_id).returncode, 0)
        self.run_id(self.call("ask", run_id, "--message", "follow up", mode="multipart"))
        self.assertEqual(self.status(run_id)["directive_count"], 11)
        bundle = self.call("brief-bundle", run_id)
        self.assertEqual((bundle.returncode, bundle.stderr), (0, ""))
        self.assertIn("## Original brief\n\nstart", bundle.stdout)
        self.assertEqual(re.findall(r"^### Directive (\d+): (\w+)$", bundle.stdout, re.M),
                         [(str(i), "queue") for i in range(1, 11)] + [("11", "ask")])
        self.assertEqual(re.findall(r"^item \d+$", bundle.stdout, re.M),
                         [json.loads(call["argv"][-1])["text"] for call in self.api_calls()])
        self.assertIn("follow up\n\n## Last result\n\nfake answer\n\nsecond part\n", bundle.stdout)
        self.assertNotIn("NOT THE FINAL ANSWER", bundle.stdout)

    def test_wait_and_result_terminate_nonempty_output_without_changing_artifact(self):
        run_id = self.run_id(self.call("run", "--role", "impl", "--message", "newline check"))
        artifact = self.root / run_id / "result.md"
        for stored, shown in (("x" * 8192, "x" * 8192 + "\n"),
                              ("already terminated\n\n", "already terminated\n\n"),
                              ("", "")):
            with self.subTest(stored_length=len(stored)):
                artifact.write_bytes(stored.encode("utf-8"))
                for command in ("wait", "result"):
                    proc = self.call(command, run_id)
                    self.assertEqual((proc.returncode, proc.stdout), (0, shown))
                self.assertEqual(artifact.read_bytes(), stored.encode("utf-8"))

    def test_failure_preserves_worker_exit_code_and_omits_tool_preamble(self):
        proc = self.call("run", "--role", "impl", "--message", "fail", mode="fail")
        run_id = self.run_id(proc, code=17)
        self.assertEqual(proc.stdout, f"id={run_id} status=failed model=openai/gpt-6.2-sol "
                                      "session=ses_fake fast=false\n")
        meta = self.status(run_id)
        self.assertEqual((meta["status"], meta["exit_code"]), ("failed", 17))
        self.assertNotIn("NOT THE FINAL ANSWER", self.call("result", run_id).stdout)
        log = (self.root / run_id / "stderr.log").read_bytes()
        for stream in (b"stdout", b"stderr"):
            self.assertNotIn(stream + b" marker 0\n", log)
            self.assertIn(stream + b" marker 249\n", log)
        self.assertIn(b"stderr final", log)
        self.assertLess(len(log), 401 * 1024)

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_git_root_stores_run_but_cli_keeps_invocation_cwd(self):
        subprocess.run(["git", "init", "-q"], cwd=self.cwd, check=True, capture_output=True)
        repo = self.cwd
        self.cwd /= "nested"
        self.cwd.mkdir()
        (repo / ".bstack/jot").mkdir(parents=True)
        run_id = self.run_id(self.call("run", "--role", "impl", "--brief", "-",
                                       stdin="in repo\n"))
        directory = self.root / run_id
        self.assertEqual(self.status(run_id)["run_dir"], str(directory))
        self.assertEqual({p.name for p in directory.iterdir()},
                         {"brief.md", "meta.json", "result.md"})
        self.assertEqual(list((repo / ".bstack").iterdir()), [repo / ".bstack/jot"])
        self.assertFalse(list(self.base.rglob("raw.jsonl")))
        self.assertFalse((self.cwd / ".bstack").exists())
        self.assertEqual(self.status(run_id)["cwd"], str(self.cwd.resolve()))

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_plugin_state_is_shared_by_linked_worktree_and_scoped_per_repo(self):
        repo = self.cwd

        def git(*args):
            subprocess.run(["git", *args], cwd=self.cwd, check=True, capture_output=True)

        git("init", "-q")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
            "commit", "-qm", "fixture", "--allow-empty")
        other = self.base / "linked"
        git("worktree", "add", "--detach", str(other))
        a = self.run_id(self.call("run", "--role", "impl", "--message", "main"))
        self.cwd = other
        self.assertEqual(self.call("result", a).stdout, "fake answer\n")
        b = self.run_id(self.call("ask", a, "--message", "linked"))
        self.assertEqual(self.status(b)["run_dir"], str(self.root / b))
        self.cwd = repo
        self.assertEqual(self.status(a)["run_dir"], str(self.root / a))
        self.assertEqual(self.status(b)["cwd"], str(other))
        self.cwd = self.base / "other" / repo.name
        self.cwd.mkdir(parents=True)
        git("init", "-q")
        elsewhere = self.call("status", a)
        self.assertEqual(elsewhere.returncode, 2)
        self.assertIn(f"run {a} belongs to {repo}; run this command from there", elsewhere.stderr)

    def test_run_records_live_under_the_plugin_copy(self):
        run_id = self.run_id(self.call("run", "--role", "impl", "--message", "test"))
        key = hashlib.sha256(os.fsencode(self.cwd)).hexdigest()[:12]
        directory = self.plugin / f"state/runs/{self.cwd.name}-{key}/{run_id}"
        self.assertEqual(self.status(run_id)["run_dir"], str(directory))
        self.assertEqual({path.name for path in directory.iterdir()},
                         {"brief.md", "meta.json", "result.md"})


    def test_guard_decides_launch_adds_brief_and_hands_its_data_to_ask(self):
        guard = self.base / "fake guard"
        log = self.base / "guard.jsonl"
        guard.write_text(f"""#!/usr/bin/env python3
import json, os, sys
request = json.load(sys.stdin)
with open({str(log)!r}, "a") as stream:
    print(json.dumps(request), file=stream)
if os.environ.get("FAKE_GUARD") == "refuse":
    sys.exit("not yet: settle the plan")
print(json.dumps({{"brief": "GUARD NOTE", "data": {{"scope": "feature"}}}}))
""", encoding="utf-8")
        guard.chmod(0o700)
        self.config["guard"] = {"impl": [str(guard), "check"]}
        self.write_config()
        parent = self.run_id(self.call("run", "--role", "impl", "--message", "build"))
        self.assertTrue(self.worker_input(parent)["brief"].endswith("build\n\nGUARD NOTE"))
        self.assertEqual(self.status(parent)["guard"], {"scope": "feature"})
        child = self.run_id(self.call("ask", parent, "--message", "again"))
        self.assertEqual(self.status(child)["guard"], {"scope": "feature"})
        requests = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual([(r["role"], r["parent"], r["parent_id"]) for r in requests],
                         [("impl", None, None), ("impl", {"scope": "feature"}, parent)])
        self.env["FAKE_GUARD"] = "refuse"
        existing = set(self.root.iterdir())
        refused = self.call("run", "--role", "impl", "--message", "build")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("not yet: settle the plan", refused.stderr)
        self.assertEqual(set(self.root.iterdir()), existing)
        self.assertFalse(refused.input_record.exists())
        self.run_id(self.call("run", "--role", "explore", "--message", "unguarded"))
        self.assertEqual(len(log.read_text().splitlines()), 3)

    def test_no_live_input_refuses_steer_queue_and_unflagged_ask(self):
        run_id = self.gated_run("--no-live-input")
        for kind in ("steer", "queue"):
            proc = self.call(kind, run_id, "--message", "change course")
            self.assertEqual(proc.returncode, 4)
            self.assertIn("takes input only from the tool that started it", proc.stderr)
        self.assertEqual(self.release_worker(run_id).returncode, 0)
        refused = self.call("ask", run_id, "--message", "unrecorded input")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("takes input only from the tool that started it", refused.stderr)
        child = self.run_id(self.call("ask", run_id, "--no-live-input", "--message", "recorded input"))
        self.assertIs(self.status(child)["live_input"], False)
        self.assertEqual(self.call("ask", child, "--message", "unrecorded").returncode, 2)
        self.assertNotIn("live_input", self.status(self.run_id(
            self.call("run", "--role", "explore", "--message", "open"))))

    def test_worker_env_drop_removes_listed_variables_from_workers(self):
        self.env.update(BLITE_LEAD_SESSION="lead", BLITE_OTHER="kept")
        run_id = self.run_id(self.call("run", "--role", "explore", "--message", "go"))
        self.assertEqual(self.worker_input(run_id)["blite_env"], ["BLITE_OTHER"])

    def test_legacy_review_run_continues_as_feature_review(self):
        original = self.run_id(self.call("run", "--role", "feature-review", "--message", "review"))
        legacy = original.replace("-feature-review-", "-review-")
        (self.root / original).rename(self.root / legacy)
        meta = json.loads((self.root / legacy / "meta.json").read_text())
        meta.update(id=legacy, role="review")
        (self.root / legacy / "meta.json").write_text(json.dumps(meta))
        child = self.run_id(self.call("ask", legacy, "--message", "again"))
        self.assertIn("-review-", child)
        self.assertEqual(self.status(child)["parent_id"], legacy)
        self.assert_preamble(child, "feature-review")

if __name__ == "__main__":
    unittest.main()
