---
name: blite-mode
description: Lead work with blite's rules and workers. A request to build a feature starts with its requirements and size agreed with the user; the lead then plans the smallest verification that proves them, has workers implement, and merges after independent review without asking again. Any other request follows the user's instructions. Use only when the user runs /blite:blite-mode, or when a session note says to invoke it again after a compaction.
---

# blite mode

Read these before you act on this request. After a compaction, read them again even if you read them before; a compaction keeps only their gist.

1. [Every agent](../../instructions/global.md): what holds for every agent, you included.
2. [Lead](../../instructions/roles/lead.md): your role.
3. [bstack-agent-run](../../docs/bstack-agent-run.md): the tool that runs workers.
4. [blite-flow](../../docs/blite-flow.md): the tool that keeps a flow's stages and plan reviews.

## Pick a playbook

| Request | Playbook |
|---|---|
| Build a feature | [feature](references/feature.md) |

Read and follow the playbook whose row covers the request. When no row does, follow the user's instructions; nothing below applies.

## What every playbook shares

- **bstack folder.** A piece of work keeps its artifacts in `.bstack/<name>/`. Every folder directly under `.bstack/` other than `archive/` is work in progress; look at them before you start, and ask the user when you cannot tell whether the request continues one. New work gets a lowercase kebab-case name, not `archive`, that exists neither as `.bstack/<name>/` nor as `.bstack/archive/<name>/`. Evidence that exists nowhere else, such as experiment or measurement results, goes in the bstack folder's `evidence/`, linked from the artifact that relies on it. Archiving is `git mv .bstack/<name> .bstack/archive/<name>` and its commit; work the user dropped is archived too.
- **Backlog.** `.bstack/backlog.md` on the base branch holds two tables: `백로그` for work to do later, with the columns `할 일 | 해소 조건 | 출처`, and `알려진 문제` for behavior that merged wrong or incomplete, with the columns `문제 | 해소 조건 | 출처`. The source is a PR URL or the run ID that found it. Add rows on the updated base branch, commit, and push.

## After a compaction

The session note names the playbook, the step, and the bstack folder that blite-flow recorded. Read that playbook and the bstack folder, then continue from that step. Do not start step 1 again.
