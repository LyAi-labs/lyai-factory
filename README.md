<div align="center">

# lyai-factory

**A spec-driven, human-gated software factory for AI coding agents.**

*AI agents write code fast. The hard part is trusting what they ship.*

[![CI](https://github.com/LyAi-labs/lyai-factory/actions/workflows/ci.yml/badge.svg)](https://github.com/LyAi-labs/lyai-factory/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LyAi-labs/lyai-factory?label=release&color=03B6E3)](https://github.com/LyAi-labs/lyai-factory/releases/tag/v1.0.0)
[![License: MIT](https://img.shields.io/badge/license-MIT-10B981.svg)](LICENSE)
[![Python 3](https://img.shields.io/badge/python-3.10%2B-0366AC.svg)](pyproject.toml)
[![TypeScript](https://img.shields.io/badge/typescript-VS%20Code%20ext-0366AC.svg)](vscode/)

<br/>

<img src="docs/lanzamiento/demo-planta3d.gif" alt="Preview of the upcoming 25-node Planta 3D dashboard for lyai-factory" width="860" />

<sub><i>Preview · upcoming 25-node <b>Planta 3D</b> UI (Three.js PBR + React + live telemetry &amp; on-demand submenus). Core harness v1.0.0 ships on <code>main</code> today.</i></sub>

</div>

---

Every code change produced by an agent (**Claude Code**, **Gemini / Antigravity**, **Codex**, or local models) goes through the same verifiable pipeline: a written spec, an isolated build, deterministic checks, independent read-only reviewers, and an explicit human decision.

**No agent merges to `main` or deploys on its own.**

> Status: reference architecture / harness extracted from a production workflow. Parts of the internal templates and UI copy are in Spanish (the original team's language); the core code is plain Python 3 and TypeScript.

## Why lyai-factory vs. ad-hoc agent loops

| Capability | Typical prompt-wrapper / agent loop | **lyai-factory** |
|---|---|---|
| Contract before coding | Free-form prompt | Validated spec with command-checked criteria (`nucleo/validar-spec.py`) |
| Write isolation | Edits directly on your working branch | Isolated `git worktree` + own branch + `nucleo/hooks/solo-worktree.py` |
| Verification | Trusts the agent's summary | Deterministic tests, lint, probes & SAST (`nucleo/verificador.py`) |
| Review independence | Same agent reviews its own diff | Clean-context read-only reviewers (`security · UI · UX · code · approver`) |
| Audit trail | Chat scrollback | `expediente.json` with SHA-256 diff hash, verdicts, cost & timings |
| Merge & deploy gate | Agent pushes or opens unvetted PRs | Human order only (`cerrar.py`, `desplegar.py`), fail-closed veto guard |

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

1. **Spec** — every input (request, log line, issue, Dependabot alert) becomes a spec with command-verifiable acceptance criteria (`docs/plantillas/`).
2. **Approval** — a human approves the spec and authorizes its cost against per-project and global daily caps.
3. **Sandbox build** — the builder agent works inside an isolated `git worktree` and branch, optionally wrapped in `bwrap`.
4. **Deterministic verifiers** — tests, type checks and probes run with zero model calls.
5. **Independent reviewers** — clean-context read-only reviewers sized by risk intensity (`nucleo/dimensionar.py`, `nucleo/router.py`). Changes to the factory itself always trigger the full panel.
6. **Evidence** — every run emits `expediente.json` containing the SHA-256 diff hash, verdicts, cost and timings.
7. **Merge / deploy** — only on explicit human order, never while an auditor veto is active, from a clean worktree, with smoke test and rollback.

## Quickstart

```bash
git clone https://github.com/LyAi-labs/lyai-factory.git && cd lyai-factory
python3 -m pip install -e ".[test]"
pytest
```

Validate a spec and inspect the live board:

```bash
python3 nucleo/validar-spec.py tests/fixture-spec.md
python3 nucleo/tablero.py
```

Connect any repository by adding a project card at `<project>/.factory/proyecto.json` (schema: [`docs/proyecto.schema.json`](docs/proyecto.schema.json)).

### VS Code companion extension (standalone)

Download the pre-built `.vsix` from [**LyAi-labs/lyai-factory-vscode**](https://github.com/LyAi-labs/lyai-factory-vscode/releases/tag/v1.0.0):

```bash
curl -LO https://github.com/LyAi-labs/lyai-factory-vscode/releases/download/v1.0.0/lyai-factory-1.0.0.vsix
code --install-extension lyai-factory-1.0.0.vsix --force
```

## Repository layout

| Path | What |
|---|---|
| `nucleo/` | Orchestrator, router, validators, verifiers, live board, agent hooks |
| `nucleo/rutas.py` | Single place where every filesystem location is resolved |
| `docs/` | Constitution, agent roles and contracts, spec templates, schema, design rules |
| `bin/factory-sync` | Copies the core into `<project>/.factory/` with version and SHA-256 (copy, never symlink) |
| `hooks/` | Git hooks: quality gate (tests + benchmark) and cross-review trailers |
| `tests/` | Model-free test suite (`pytest` runs every `test_*.py`) |
| `vscode/` | VS Code extension: live board, approvals and master switch |
| `docs/lanzamiento/` | Launch kit, demo GIF, social preview card and social post scripts |

## Configuration

Nothing is hard-coded to a host. `nucleo/rutas.py` resolves every path from environment variables:

| Variable | Default |
|---|---|
| `FACTORY_HOME` | this repository |
| `FACTORY_WORKSPACE` | parent directory of `FACTORY_HOME` |
| `FACTORY_APP_ROOT` | `<FACTORY_WORKSPACE>/app` (managed projects) |
| `FACTORY_WIKI_PAGES` | `<FACTORY_WORKSPACE>/wiki/pages` (versioned specs) |
| `FACTORY_STATE_DIR` | `$XDG_STATE_HOME/lyai-factory`, else `<FACTORY_HOME>/.factory-state` |

## Community & Security

- **Contributing:** [`CONTRIBUTING.md`](CONTRIBUTING.md)
- **Code of Conduct:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- **Security vulnerabilities:** report privately via [`SECURITY.md`](SECURITY.md) / GitHub Security Advisories
- **License:** [MIT](LICENSE)
