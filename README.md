# rattle-audit-kit

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](rattle_audit.py)
[![Zero dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#requirements)
[![Audited commit](https://img.shields.io/badge/anthropics%2Frattle-3237c1496bb7-orange.svg)](https://github.com/anthropics/rattle/commit/3237c1496bb7)
[![Dataset on HF](https://img.shields.io/badge/%F0%9F%A4%97%20dataset-rattle--proof--surface--audit-ffcc4d.svg)](https://huggingface.co/datasets/prakash4946/rattle-proof-surface-audit)

Three small, zero-dependency scripts to **audit Anthropic's 12.8M-line [Rattle](https://github.com/anthropics/rattle) proof-carrying compiler**, **extract its official Agent Skills**, and **reproduce its verifier-first and threat-model demos**.

Anthropic released `anthropics/rattle` on December 17, 2026 (initial commit `3237c1496bb7`) as a research preview. Instead of repeating headlines, this kit measures what is actually in the repository.

## What the audit found (commit `3237c1496bb7`)

| Metric | Value |
|---|---:|
| Files in the repository | **59,108** |
| Lines of code and proofs | **12,850,146** (~12.85M) |
| Rattle source (`.rt`) files / lines | 7,993 / 1,392,114 |
| `.rt` files containing contracts | 3,733 (46.7%) |
| `requires { ... }` clauses | 15,969 |
| `ensures { ... }` clauses | 25,214 |
| Contract density (per 1k `.rt` lines) | 29.58 |
| Verified `unsafe { ... }` blocks | 2,223 |
| AnTT proof + lemma lines / `.rt` lines (inside `rattle/`) | **1.53x** |
| `.antt` files / lines across the whole repo | 41,331 / 9,703,324 |
| Bazel `proved = False` targets | 523 |
| Bazel non-empty `axioms = [...]` opt-ins | 11 |

Full report: [`results/rattle_audit_output.md`](results/rattle_audit_output.md) · machine-readable: [`results/rattle_audit_output.json`](results/rattle_audit_output.json) · dataset mirror: [Hugging Face](https://huggingface.co/datasets/prakash4946/rattle-proof-surface-audit)

## Contents

| File | What it does |
|---|---|
| [`rattle_audit.py`](rattle_audit.py) | Walks a checkout of `anthropics/rattle` and quantifies the verified surface vs. the trusted base: `.rt` contracts, verified `unsafe`, AnTT `proofs/` vs `specs/`, `proved = False` targets and axiom opt-ins. Writes Markdown + JSON. |
| [`rattle_skill_extractor.sh`](rattle_skill_extractor.sh) | Checks Linux x86-64 / AVX2 / AVX-512 / RAM / disk / toolchain readiness and installs Anthropic's official `rattle` and `antt` Agent Skills (5 files) into Claude Code, Cursor or Codex. |
| [`verifier_harness_demo.py`](verifier_harness_demo.py) | Four-stage demo: unit tests pass 5/5 on a buggy LZ77 `copy_back`; contract checking finds the minimal counterexample in 3 states; the repaired version is verified across all 324 states; and Rattle's stack-overflow "vacuous satisfaction" caveat is reproduced. |
| [`results/`](results/) | Audit output for commit `3237c1496bb7`. |

## Quick start

```bash
git clone https://github.com/prakash4946/rattle-audit-kit.git
cd rattle-audit-kit

# 1. Audit Rattle (clones anthropics/rattle for you)
python3 rattle_audit.py --clone ./rattle-repo --json results/rattle_audit_output.json --markdown results/rattle_audit_output.md

#    ...or audit an existing checkout pinned to the audited commit
#    (full SHA 3237c1496bb7566637d2bacf51c67d8c984d4e56; --clone fetches
#    exactly this commit and verifies HEAD, refusing an unpinned tree)
git clone https://github.com/anthropics/rattle.git
git -C rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
python3 rattle_audit.py --repo ./rattle --json audit.json --markdown audit.md

# 2. Check hardware readiness / install the official Agent Skills
./rattle_skill_extractor.sh --check
./rattle_skill_extractor.sh --install claude --from-github
#   also: --install cursor --from-github | --install codex --from-github

# 3. Run the verifier-harness demo
python3 verifier_harness_demo.py
```

## Sample output

`verifier_harness_demo.py`:

```text
=== Stage 1: Unit Tests (Plausibility Gate) ===
  agent_fast_copy_back_buggy:    5/5 unit tests passed (LOOKS SHIPPABLE!)

=== Stage 2: Rattle-Style Contract Verification (requires / ensures) ===
  agent_fast_copy_back_buggy:    verified=False (checked 3 states)
  Minimal counterexample found:  out=[1], distance=1, length=2
    expected (twin): [1, 1, 1]
    got (buggy):     [1, 1]

=== Stage 3: Verified Repair ===
  agent_fast_copy_back_verified: verified=True (exhaustively checked 324 states, 0 counterexamples)

=== Stage 4: Rattle Threat-Model Subtlety (Stack Overflow) ===
  verified_recursive_sum(0..49) matches n*(n+1)//2: True
  verified_recursive_sum(500) -> ABORTED (Stack Overflow / RecursionError)!
  Takeaway (rattle/docs/THREAT_MODEL.md): No wrong value was returned, so the
  postcondition is vacuously satisfied — you STILL must run binaries to verify progress.
```

Showcase examples from the audit (`rattle/examples/`):

| Example | `.rt` Lines | `.antt` Lines | Proof/Code Ratio | `requires` | `ensures` | `unsafe` |
|---|---:|---:|---:|---:|---:|---:|
| `ray_tracer` | 6,443 | 28,358 | 4.4x | 111 | 282 | 0 |
| `zlib` | 7,493 | 19,976 | 2.67x | 136 | 156 | 0 |
| `exprc` | 858 | 7,485 | 8.72x | 2 | 19 | 0 |
| `rounding` | 256 | 4,811 | 18.79x | 3 | 22 | 0 |
| `chunks` | 101 | 269 | 2.66x | 4 | 6 | 0 |

## Requirements

- Python 3.9+ (standard library only) and `git` for `rattle_audit.py`
- Bash for `rattle_skill_extractor.sh` (Linux)
- No third-party packages

## Notes

- This is an independent audit by [prakash4946](https://github.com/prakash4946). It is not affiliated with or endorsed by Anthropic. All numbers describe `anthropics/rattle` at commit `3237c1496bb7`; later commits may differ.
- Upstream is pinned to commit `3237c1496bb7566637d2bacf51c67d8c984d4e56` in both scripts (skill downloads and `--clone`); per-file sha256 hashes for the skill files are omitted because they could not be fetched reliably when the pin was added — the commit pin is the integrity anchor.
- Counts are produced by text scanning (regex over source files), so treat them as close measurements, not as a re-run of Rattle's own proof checker.

## Links

- Personal site: https://prakash4946.github.io
- Audit dataset: https://huggingface.co/datasets/prakash4946/rattle-proof-surface-audit
- Upstream project: https://github.com/anthropics/rattle

## License

[MIT](LICENSE) © 2026 prakash4946
