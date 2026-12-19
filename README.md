# lyai-factory

**A spec-driven, human-gated software factory for AI coding agents.**

AI agents write code fast; the hard part is trusting what they ship. lyai-factory is the harness LyAi-labs
uses so that every code change made by an agent (Claude Code, Gemini/Antigravity, Codex, local models) goes
through the same verifiable path: a written spec, an isolated build, deterministic checks, independent
reviewers and a final human decision. No agent merges to `main` or deploys on its own.

> Status: reference architecture / harness, extracted from a production setup. Interfaces and docs are
> partly in Spanish (the language of the original team); the code is plain Python 3 and TypeScript.

## The 7 stages

```text
 ┌──────────┐   ┌────────────┐   ┌──────────────────┐   ┌─────────────────────┐
 │ 1. Spec  │──▶│ 2. Approval│──▶│ 3. Sandbox build │──▶│ 4. Deterministic    │
 │ (FTD/SDD)│   │  (human)   │   │  git worktree +  │   │    verifiers        │
 └──────────┘   └────────────┘   │  own branch      │   │ tests · lint · SAST │
                                 └──────────────────┘   └──────────┬──────────┘
                                                                   ▼
 ┌──────────────────┐   ┌────────────────────────┐   ┌─────────────────────────┐
 │ 7. Merge/deploy  │◀──│ 6. Evidence file       │◀──│ 5. Independent reviewers│
 │ human order only │   │ expediente.json+SHA-256│   │ security · UI · UX ·    │
 │ veto-aware       │   │                        │   │ code · approver         │
 └──────────────────┘   └────────────────────────┘   └─────────────────────────┘
```

1. **Spec** — every input (a request, a log line, an issue, a Dependabot alert) becomes a spec with
   acceptance criteria that can be checked by a command (`nucleo/validar-spec.py`, templates in `docs/plantillas/`).
2. **Approval** — a human approves the spec; approval also authorises its cost (per-project and global daily caps).
3. **Sandbox build** — the builder agent works in its own `git worktree` and branch, optionally inside a
   `bwrap` sandbox, with write access limited to that worktree (`nucleo/hooks/solo-worktree.py`).
4. **Deterministic verifiers** — tests, type checks and probes run without models (`nucleo/verificador.py`).
5. **Independent reviewers** — read-only reviewers with clean context; how many depends on the task's
   risk intensity (`nucleo/dimensionar.py`, `nucleo/router.py`). Changes to the factory itself always get the full panel.
6. **Evidence** — each run writes `expediente.json` with the diff hash (SHA-256), verdicts, cost and timings.
7. **Merge / deploy** — only on an explicit human order (`nucleo/cerrar.py`, `nucleo/desplegar.py`), never
   while an auditor veto is active, from a clean worktree, with smoke test and automatic rollback.

## Repository layout

| Path | What |
|---|---|
| `nucleo/` | Orchestrator, router, validators, verifiers, live board, agent hooks |
| `nucleo/rutas.py` | The single place where every filesystem location is resolved (see Configuration) |
| `docs/` | Constitution, agent roles and contracts, spec templates, project-card schema, design-system rules |
| `bin/factory-sync` | Copies the core into `<project>/.factory/` with version and SHA-256 (a copy, never a symlink) |
| `hooks/` | Git hooks: quality gate (tests + benchmark) and cross-review trailers |
| `tests/` | Model-free test-suite (each `test_*.py` is a standalone script; `pytest` runs them all) |
| `vscode/` | VS Code extension: live board, approvals, master switch |

## Quickstart

```bash
git clone https://github.com/LyAi-labs/lyai-factory.git && cd lyai-factory
python3 -m pip install -e ".[test]"
pytest
```

Then validate a spec and look at the board:

```bash
python3 nucleo/validar-spec.py tests/fixture-spec.md
python3 nucleo/tablero.py
```

A project joins the factory with a card at `<project>/.factory/proyecto.json` (schema: `docs/proyecto.schema.json`).

## Configuration

Nothing is hard-coded to a host. `nucleo/rutas.py` resolves every path from environment variables:

| Variable | Default |
|---|---|
| `FACTORY_HOME` | this repository |
| `FACTORY_WORKSPACE` | parent directory of `FACTORY_HOME` |
| `FACTORY_APP_ROOT` | `<FACTORY_WORKSPACE>/app` (managed projects) |
| `FACTORY_WIKI_PAGES` | `<FACTORY_WORKSPACE>/wiki/pages` (where specs are versioned) |
| `FACTORY_STATE_DIR` | `$XDG_STATE_HOME/lyai-factory`, else `<FACTORY_HOME>/.factory-state` |
| `FACTORY_WORKTREES_DIR` | `<FACTORY_STATE_DIR>` |
| `AURELIUS_VETO_FILE` | `<FACTORY_STATE_DIR>/veto.json` — `{"active": true}` blocks merges, pushes and deploys |
| `FACTORY_NOTIFY_CMD` | empty (notifications off); called as `<cmd> <text> --tag <tag>` |
| `FACTORY_PREVIEW_URL` | empty (no public preview links) |
| `FACTORY_PUBLISH_DIR` | empty (nothing is published to a web root) |

The VS Code extension reads the same variables or the `factoria.*` settings (`factoria.home`,
`factoria.stateDir`, `factoria.appRoot`, `factoria.wikiPages`, `factoria.previewBaseUrl`).

## Security

- **No shell interpolation.** Deploy, smoke and rollback commands run with `shell=False`; command strings are
  split with `shlex` and anything containing shell metacharacters (`;`, `&&`, `|`, `` ` ``, `$()`, `${}`,
  redirections, newlines) is rejected before anything runs. CI fails on any `shell=True` in `nucleo/`, `bin/` or `hooks/`.
- **Private state.** State directories are created `0700` and sensitive files are written atomically with
  mode `0600`; temporary files use `tempfile` (no fixed `/tmp` paths).
- **Fail-closed veto.** An unreadable or invalid veto file counts as an active veto (`nucleo/hooks/pre-push`).
- **Least privilege for agents.** Reviewers run read-only (`nucleo/hooks/solo-lectura-bash.py`); the builder
  can only write inside its worktree; secrets are scrubbed before anything reaches a model or dashboard.
- **Humans decide.** Merge, push and deploy require an explicit human order.

Please report vulnerabilities privately through GitHub's *Report a vulnerability* (Security tab) rather than in a public issue.

## Trademarks

Claude, Claude Code and Anthropic are trademarks of Anthropic, PBC. Gemini, Antigravity and Google are
trademarks of Google LLC. Codex and OpenAI are trademarks of OpenAI. VS Code and Visual Studio Code are
trademarks of Microsoft Corporation. These names are used only to identify the tools this harness can
drive; this project is not affiliated with, endorsed or sponsored by any of these companies.

## License

MIT — see [`LICENSE`](LICENSE) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
