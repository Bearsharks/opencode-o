# blite

새 기능 하나를 증거로 끝까지 만듭니다.

사용자와는 요구사항과 작업 크기만 정합니다. 그 뒤 단계는 계획(요구사항, 설계, 검증), 구현, 정리와 PR, 검수와 병합이고, 에이전트가 다시 묻지 않고 진행합니다. 순서와 조건은 [기능 playbook](skills/blite-mode/references/feature.md)에 있습니다. playbook은 흐름 스킬 `blite-mode`의 `references/`에 흐름마다 하나씩 두고, 모든 흐름이 함께 쓰는 약속(bstack 폴더, 백로그)은 그 스킬 본문에 둡니다.

```bash
claude plugin marketplace add /path/to/opencode-o
claude plugin install blite@opencode-o
```

설치본은 이 폴더를 그대로 읽으므로 여기서 고친 내용이 다음 세션부터 반영됩니다. 대상 레포에서 `claude`를 띄우고 `/blite:blite-mode <요청>`으로 시작합니다. 기능을 만드는 요청이 아니면 playbook 없이 사용자의 지시를 따릅니다. 계획만 쓰려면 `/blite:blite-plan`을 씁니다.

- 작업자는 모두 `oc-lite`로 돕니다. 역할별 모델과 지침 파일은 `config/models.json`에서 고치고 `bin/bstack-agent-run config`로 확인합니다. 실행 기록은 `state/runs/`에 남습니다.
- 작업자를 띄우는 도구의 사용법은 [docs/bstack-agent-run.md](docs/bstack-agent-run.md)에, 기능의 단계와 plan-review 도구는 [docs/blite-flow.md](docs/blite-flow.md)에 있습니다.
- 사용자에게 한 마지막 답변이 영어면 [Stop 훅](hooks/korean-reply.py)이 한 번 막고 한국어로 다시 답하게 합니다. 헤드리스 실행(`claude -p`)은 건너뜁니다. 끄려면 `/hooks`에서 끕니다.
- `/blite:blite-mode`를 쓴 세션이 압축되면 [SessionStart 훅](hooks/reload-blite-mode.py)이 리드에게 blite-mode 스킬을 다시 부르라고 지시하면서 `blite-flow`가 기록한 playbook, 단계, bstack 폴더를 알려 주고, 리드는 스킬이 가리키는 문서를 다시 읽고 그 단계부터 이어 갑니다. 압축 요약에는 규칙의 요지만 남기 때문입니다.
- CI와 리뷰 코멘트 처리는 아직 없습니다.

## blite를 고칠 때

- 무엇을 어디에 두는지는 [구조 기준](ARCHITECTURE.md)에, 고치는 절차는 [MAINTAINING.md](MAINTAINING.md)에 있습니다.
