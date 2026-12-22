#!/usr/bin/env python3
"""
rattle_audit.py — Quantify the Verified Surface vs. Trusted Computing Base (TCB)
of Anthropic's Rattle repository (https://github.com/anthropics/rattle).

Zero third-party dependencies (Python 3.9+ stdlib only).

Usage:
  python3 rattle_audit.py --repo ./rattle
  python3 rattle_audit.py --repo ./rattle --json audit.json --markdown audit.md
  python3 rattle_audit.py --clone /tmp/rattle-repo
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "target", ".lake", "bazel-bin", "bazel-out", "bazel-testlogs", "__pycache__", "node_modules"}

# Pin upstream to the audited commit (full SHA from results/rattle_audit_output.json).
# Never audit a moving branch: results must describe exactly this tree.
AUDITED_COMMIT = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
UPSTREAM_URL = "https://github.com/anthropics/rattle.git"
MAX_FILE_BYTES = 10 * 1024 * 1024  # skip files larger than 10 MiB


def read_text_capped(fpath: Path) -> str | None:
    """Read a regular, non-symlink file up to MAX_FILE_BYTES, else None.

    Guards against symlink escapes, FIFOs/devices, and memory exhaustion
    from a single huge file in an untrusted checkout. The size is
    re-checked on the bytes actually read (TOCTOU-safe enough here).
    """
    try:
        st = fpath.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    if st.st_size > MAX_FILE_BYTES:
        return None
    try:
        with fpath.open("rb") as fh:
            raw = fh.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None
    if len(raw) > MAX_FILE_BYTES:
        return None
    return raw.decode("utf-8", errors="ignore")


def md_escape(value: object) -> str:
    """Escape untrusted text (commit subjects, directory names) for Markdown.

    Newlines collapse to spaces; pipe/backtick/brackets are escaped so a
    crafted name cannot break tables, code spans, or inject links.
    """
    text = str(value).replace("\r", " ").replace("\n", " ")
    for ch in ("\\", "`", "|", "[", "]"):
        text = text.replace(ch, "\\" + ch)
    return text


def verify_pinned_head(repo: Path) -> str:
    """Return HEAD sha, raising SystemExit unless it is the audited commit."""
    try:
        head = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        raise SystemExit(f"Error: cannot read HEAD of {repo}; expected pinned commit {AUDITED_COMMIT}.")
    if head != AUDITED_COMMIT:
        raise SystemExit(
            f"Error: {repo} HEAD is {head}, not the audited commit {AUDITED_COMMIT}. "
            "Refusing to audit an unpinned tree.")
    return head


def clone_pinned(repo: Path) -> None:
    """Fetch exactly AUDITED_COMMIT (shallow) and verify HEAD afterwards."""
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(["git", "-C", str(repo), "init", "-q"])
    subprocess.check_call(["git", "-C", str(repo), "remote", "add", "origin", UPSTREAM_URL])
    subprocess.check_call(["git", "-C", str(repo), "fetch", "--depth", "1", "origin", AUDITED_COMMIT])
    subprocess.check_call(["git", "-C", str(repo), "checkout", "-q", "FETCH_HEAD"])
    verify_pinned_head(repo)

RE_REQUIRES = re.compile(r"\brequires\s*\{")
RE_ENSURES = re.compile(r"\bensures\s*\{")
RE_TOTAL_ATTR = re.compile(r"#!?\[\s*total\s*\]")
RE_UNSAFE_BLOCK = re.compile(r"\bunsafe\s*\{")
RE_UNPROVED_RT = re.compile(r"\bunproved\b")
RE_PROVED_FALSE = re.compile(r"proved\s*=\s*False")
RE_BAZEL_AXIOMS = re.compile(r"\baxioms\s*=\s*\[([^\]]*)\]", re.DOTALL)
RE_ANTT_UNFOLDING = re.compile(r"^\s*unfolding\b", re.MULTILINE)
RE_ANTT_DATA = re.compile(r"^\s*data\s+[A-Za-z_]", re.MULTILINE)
RE_ANTT_DEF = re.compile(r"^([A-Za-z_][A-Za-z0-9_'-]*)\s*:", re.MULTILINE)
RE_ANTT_AXIOM = re.compile(r"^\s*(?:axiom|postulate)\b", re.MULTILINE)


def git_commit_info(repo: Path) -> dict[str, str]:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "log", "-1", "--format=%H|%ci|%s"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        sha, date, msg = out.split("|", 2)
        return {"commit": sha, "date": date, "subject": msg}
    except Exception:
        return {"commit": "unknown", "date": "unknown", "subject": "unknown"}


def count_lines(text: str) -> tuple[int, int]:
    lines = text.splitlines()
    non_empty = sum(1 for ln in lines if ln.strip())
    return len(lines), non_empty


def audit_repo(repo: Path) -> dict[str, Any]:
    if not (repo / "rattle").is_dir() or not (repo / "antt").is_dir():
        raise SystemExit(f"Error: {repo} does not look like an anthropics/rattle checkout.")

    components: dict[str, dict[str, Any]] = {}
    for comp in ("rattle", "antt", "x86-model", "skills"):
        components[comp] = {
            "files": 0,
            "total_lines": 0,
            "non_empty_lines": 0,
            "by_ext": defaultdict(lambda: {"files": 0, "lines": 0}),
        }

    rt_stats = {
        "files": 0,
        "total_lines": 0,
        "non_empty_lines": 0,
        "requires_clauses": 0,
        "ensures_clauses": 0,
        "total_attrs": 0,
        "unsafe_blocks": 0,
        "unproved_markers_in_rt": 0,
        "files_with_contracts": 0,
    }

    rattle_antt_split = {
        "specs": {"files": 0, "lines": 0},
        "proofs": {"files": 0, "lines": 0},
        "lemmas": {"files": 0, "lines": 0},
        "logic": {"files": 0, "lines": 0},
        "other": {"files": 0, "lines": 0},
    }

    antt_global = {
        "files": 0,
        "total_lines": 0,
        "type_signatures": 0,
        "data_decls": 0,
        "unfolding_directives": 0,
        "axiom_or_postulate_lines": 0,
    }

    bazel_stats = {
        "build_files": 0,
        "proved_false_targets": 0,
        "unproved_mentions": 0,
        "axiom_opt_ins": 0,
        "proved_false_examples": [],
    }

    rattle_subdirs: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "rt_lines": 0, "antt_lines": 0})
    example_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"rt_files": 0, "rt_lines": 0, "antt_files": 0, "antt_lines": 0, "requires": 0, "ensures": 0, "unsafe": 0}
    )

    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS
                   and not (Path(root) / d).is_symlink()]
        rel_root = Path(root).relative_to(repo)
        parts = rel_root.parts
        top = parts[0] if parts else ""

        for fname in files:
            fpath = Path(root) / fname
            ext = fpath.suffix.lower() or fname.lower()
            is_text = ext in {
                ".rt", ".antt", ".lean", ".rs", ".bzl", ".bazel", ".py", ".sh",
                ".md", ".c", ".h", ".s", ".asm", ".toml", ".json", ".js", ".txt",
                "build.bazel", "build", "module.bazel", "cargo.toml", "makefile",
            } or fname in {"BUILD", "BUILD.bazel", "MODULE.bazel"}

            if top in components:
                components[top]["files"] += 1

            if not is_text:
                continue

            text = read_text_capped(fpath)
            if text is None:
                continue

            total_ln, non_empty_ln = count_lines(text)

            if top in components:
                components[top]["total_lines"] += total_ln
                components[top]["non_empty_lines"] += non_empty_ln
                ext_key = fpath.suffix.lower() if fpath.suffix else fname
                components[top]["by_ext"][ext_key]["files"] += 1
                components[top]["by_ext"][ext_key]["lines"] += total_ln

            if top == "rattle" and len(parts) >= 2:
                sub = parts[1]
                rattle_subdirs[sub]["files"] += 1
                if ext == ".rt":
                    rattle_subdirs[sub]["rt_lines"] += total_ln
                elif ext == ".antt":
                    rattle_subdirs[sub]["antt_lines"] += total_ln

            # Rattle source (.rt)
            if ext == ".rt":
                req = len(RE_REQUIRES.findall(text))
                ens = len(RE_ENSURES.findall(text))
                tot = len(RE_TOTAL_ATTR.findall(text))
                uns = len(RE_UNSAFE_BLOCK.findall(text))
                unp = len(RE_UNPROVED_RT.findall(text))

                rt_stats["files"] += 1
                rt_stats["total_lines"] += total_ln
                rt_stats["non_empty_lines"] += non_empty_ln
                rt_stats["requires_clauses"] += req
                rt_stats["ensures_clauses"] += ens
                rt_stats["total_attrs"] += tot
                rt_stats["unsafe_blocks"] += uns
                rt_stats["unproved_markers_in_rt"] += unp
                if req > 0 or ens > 0:
                    rt_stats["files_with_contracts"] += 1

                if top == "rattle" and len(parts) >= 3 and parts[1] == "examples":
                    ex = parts[2]
                    example_stats[ex]["rt_files"] += 1
                    example_stats[ex]["rt_lines"] += total_ln
                    example_stats[ex]["requires"] += req
                    example_stats[ex]["ensures"] += ens
                    example_stats[ex]["unsafe"] += uns

            # AnTT proof/spec files (.antt)
            elif ext == ".antt":
                antt_global["files"] += 1
                antt_global["total_lines"] += total_ln
                antt_global["type_signatures"] += len(RE_ANTT_DEF.findall(text))
                antt_global["data_decls"] += len(RE_ANTT_DATA.findall(text))
                antt_global["unfolding_directives"] += len(RE_ANTT_UNFOLDING.findall(text))
                antt_global["axiom_or_postulate_lines"] += len(RE_ANTT_AXIOM.findall(text))

                if top == "rattle":
                    if "specs" in parts:
                        bucket = "specs"
                    elif "proofs" in parts:
                        bucket = "proofs"
                    elif "lemmas" in parts:
                        bucket = "lemmas"
                    elif len(parts) >= 2 and parts[1] == "logic":
                        bucket = "logic"
                    else:
                        bucket = "other"
                    rattle_antt_split[bucket]["files"] += 1
                    rattle_antt_split[bucket]["lines"] += total_ln

                    if len(parts) >= 3 and parts[1] == "examples":
                        ex = parts[2]
                        example_stats[ex]["antt_files"] += 1
                        example_stats[ex]["antt_lines"] += total_ln

            # Bazel BUILD files
            elif fname in {"BUILD", "BUILD.bazel"}:
                bazel_stats["build_files"] += 1
                pf = len(RE_PROVED_FALSE.findall(text))
                if pf:
                    bazel_stats["proved_false_targets"] += pf
                    if len(bazel_stats["proved_false_examples"]) < 15:
                        bazel_stats["proved_false_examples"].append(str(fpath.relative_to(repo)))
                bazel_stats["unproved_mentions"] += len(RE_UNPROVED_RT.findall(text))
                for m in RE_BAZEL_AXIOMS.finditer(text):
                    if m.group(1).strip():
                        bazel_stats["axiom_opt_ins"] += 1

    # Convert nested defaultdicts for JSON serialization
    comp_clean = {}
    for k, v in components.items():
        top_exts = sorted(v["by_ext"].items(), key=lambda kv: kv[1]["lines"], reverse=True)[:8]
        comp_clean[k] = {
            "files": v["files"],
            "total_lines": v["total_lines"],
            "non_empty_lines": v["non_empty_lines"],
            "top_extensions": {ext: stats for ext, stats in top_exts},
        }

    proof_to_code_ratio = (
        round((rattle_antt_split["proofs"]["lines"] + rattle_antt_split["lemmas"]["lines"]) / rt_stats["total_lines"], 2)
        if rt_stats["total_lines"]
        else 0.0
    )

    return {
        "repo": str(repo),
        "git": git_commit_info(repo),
        "components": comp_clean,
        "rattle_source": rt_stats,
        "rattle_antt_split": rattle_antt_split,
        "antt_global": antt_global,
        "bazel_verification_gates": bazel_stats,
        "rattle_subdirs": dict(sorted(rattle_subdirs.items(), key=lambda kv: kv[1]["rt_lines"] + kv[1]["antt_lines"], reverse=True)),
        "examples": dict(sorted(example_stats.items(), key=lambda kv: kv[1]["rt_lines"] + kv[1]["antt_lines"], reverse=True)),
        "derived_ratios": {
            "rattle_proof_and_lemma_to_rt_line_ratio": proof_to_code_ratio,
            "contracts_per_1k_rt_lines": round(
                1000.0 * (rt_stats["requires_clauses"] + rt_stats["ensures_clauses"]) / max(rt_stats["total_lines"], 1), 2
            ),
            "pct_rt_files_with_contracts": round(
                100.0 * rt_stats["files_with_contracts"] / max(rt_stats["files"], 1), 1
            ),
        },
    }


def to_markdown(data: dict[str, Any]) -> str:
    g = data["git"]
    lines = [
        "# Anthropic Rattle — Verified Surface & TCB Audit",
        "",
        f"- **Commit**: `{md_escape(g['commit'][:12])}` ({md_escape(g['date'])}) — {md_escape(g['subject'])}",
        "",
        "## 1. Repository Footprint by Component",
        "",
        "| Component | Files | Text Lines | Top Languages (Lines) |",
        "|---|---:|---:|---|",
    ]
    for name in ("rattle", "antt", "x86-model", "skills"):
        c = data["components"][name]
        top = ", ".join(f"`{md_escape(ext)}`: {st['lines']:,}" for ext, st in list(c["top_extensions"].items())[:4])
        lines.append(f"| `{name}/` | {c['files']:,} | {c['total_lines']:,} | {top} |")

    rt = data["rattle_source"]
    dr = data["derived_ratios"]
    lines += [
        "",
        "## 2. Rattle Source (`.rt`) & Contract Density",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| `.rt` files | {rt['files']:,} |",
        f"| `.rt` total lines | {rt['total_lines']:,} |",
        f"| `.rt` files containing contracts | {rt['files_with_contracts']:,} ({dr['pct_rt_files_with_contracts']}%) |",
        f"| `requires {{ ... }}` clauses | {rt['requires_clauses']:,} |",
        f"| `ensures {{ ... }}` clauses | {rt['ensures_clauses']:,} |",
        f"| Contract density (per 1k `.rt` lines) | {dr['contracts_per_1k_rt_lines']} |",
        f"| `#[total]` / `#![total]` attributes | {rt['total_attrs']:,} |",
        f"| `unsafe {{ ... }}` blocks (verified in Rattle) | {rt['unsafe_blocks']:,} |",
        "",
        "## 3. AnTT Proof vs. Spec Surface inside `rattle/`",
        "",
        "| Layer | Files | Lines |",
        "|---|---:|---:|",
    ]
    for bucket, st in data["rattle_antt_split"].items():
        lines.append(f"| `{bucket}` | {st['files']:,} | {st['lines']:,} |")
    lines.append(f"| **Proof+Lemma / `.rt` Line Ratio** | — | **{dr['rattle_proof_and_lemma_to_rt_line_ratio']}x** |")

    ag = data["antt_global"]
    bz = data["bazel_verification_gates"]
    lines += [
        "",
        "## 4. Global AnTT Surface & Bazel Verification Escape Hatches",
        "",
        "| Metric | Count |",
        "|---|---:|",
        f"| Total `.antt` files across repo | {ag['files']:,} |",
        f"| Total `.antt` lines across repo | {ag['total_lines']:,} |",
        f"| Top-level AnTT type signatures / theorems | {ag['type_signatures']:,} |",
        f"| AnTT `data` declarations (inductive / HITs) | {ag['data_decls']:,} |",
        f"| Controlled `unfolding` directives | {ag['unfolding_directives']:,} |",
        f"| Bazel `BUILD` files scanned | {bz['build_files']:,} |",
        f"| Bazel `proved = False` targets | {bz['proved_false_targets']:,} |",
        f"| Bazel non-empty `axioms = [...]` opt-ins | {bz['axiom_opt_ins']:,} |",
        "",
        "## 5. Showcase Examples (`rattle/examples/`)",
        "",
        "| Example | `.rt` Lines | `.antt` Lines | Proof/Code Ratio | `requires` | `ensures` | `unsafe` |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for ex, st in data["examples"].items():
        ratio = round(st["antt_lines"] / max(st["rt_lines"], 1), 2)
        lines.append(
            f"| `{md_escape(ex)}` | {st['rt_lines']:,} | {st['antt_lines']:,} | {ratio}x | {st['requires']:,} | {st['ensures']:,} | {st['unsafe']:,} |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Audit Anthropic's Rattle repo TCB vs verified surface.")
    ap.add_argument("--repo", type=Path, help="Path to local anthropics/rattle checkout")
    ap.add_argument("--clone", type=Path, help=f"Fetch anthropics/rattle at pinned commit {AUDITED_COMMIT} into this directory first")
    ap.add_argument("--json", type=Path, help="Write JSON report to path")
    ap.add_argument("--markdown", type=Path, help="Write Markdown report to path")
    args = ap.parse_args()

    repo = args.repo
    if args.clone:
        repo = args.clone
        if not repo.exists():
            clone_pinned(repo)
        else:
            verify_pinned_head(repo)
    if not repo:
        ap.error("Provide --repo PATH or --clone PATH")

    data = audit_repo(repo)
    md = to_markdown(data)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(md, encoding="utf-8")

    print(md)


if __name__ == "__main__":
    main()
