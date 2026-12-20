# Anthropic Rattle — Verified Surface & TCB Audit

- **Commit**: `3237c1496bb7` (2026-12-17 10:59:25 -0800) — Initial release

## 1. Repository Footprint by Component

| Component | Files | Text Lines | Top Languages (Lines) |
|---|---:|---:|---|
| `rattle/` | 33,691 | 4,711,097 | `.antt`: 3,199,291, `.rt`: 1,392,114, `.bazel`: 37,297, `.rs`: 36,279 |
| `antt/` | 24,028 | 7,888,044 | `.antt`: 6,357,000, `.rs`: 1,241,249, `.txt`: 149,256, `.json`: 59,078 |
| `x86-model/` | 1,384 | 250,281 | `.antt`: 147,033, `.lean`: 97,676, `.md`: 2,726, `.c`: 1,980 |
| `skills/` | 5 | 724 | `.md`: 724 |

## 2. Rattle Source (`.rt`) & Contract Density

| Metric | Value |
|---|---:|
| `.rt` files | 7,993 |
| `.rt` total lines | 1,392,114 |
| `.rt` files containing contracts | 3,733 (46.7%) |
| `requires { ... }` clauses | 15,969 |
| `ensures { ... }` clauses | 25,214 |
| Contract density (per 1k `.rt` lines) | 29.58 |
| `#[total]` / `#![total]` attributes | 1,852 |
| `unsafe { ... }` blocks (verified in Rattle) | 2,223 |

## 3. AnTT Proof vs. Spec Surface inside `rattle/`

| Layer | Files | Lines |
|---|---:|---:|
| `specs` | 4,472 | 397,969 |
| `proofs` | 8,670 | 1,018,849 |
| `lemmas` | 4,353 | 1,115,457 |
| `logic` | 1,967 | 389,482 |
| `other` | 1,258 | 277,534 |
| **Proof+Lemma / `.rt` Line Ratio** | — | **1.53x** |

## 4. Global AnTT Surface & Bazel Verification Escape Hatches

| Metric | Count |
|---|---:|
| Total `.antt` files across repo | 41,331 |
| Total `.antt` lines across repo | 9,703,324 |
| Top-level AnTT type signatures / theorems | 35,522 |
| AnTT `data` declarations (inductive / HITs) | 5,474 |
| Controlled `unfolding` directives | 179,268 |
| Bazel `BUILD` files scanned | 2,045 |
| Bazel `proved = False` targets | 523 |
| Bazel non-empty `axioms = [...]` opt-ins | 11 |

## 5. Showcase Examples (`rattle/examples/`)

| Example | `.rt` Lines | `.antt` Lines | Proof/Code Ratio | `requires` | `ensures` | `unsafe` |
|---|---:|---:|---:|---:|---:|---:|
| `ray_tracer` | 6,443 | 28,358 | 4.4x | 111 | 282 | 0 |
| `zlib` | 7,493 | 19,976 | 2.67x | 136 | 156 | 0 |
| `exprc` | 858 | 7,485 | 8.72x | 2 | 19 | 0 |
| `rounding` | 256 | 4,811 | 18.79x | 3 | 22 | 0 |
| `chunks` | 101 | 269 | 2.66x | 4 | 6 | 0 |
