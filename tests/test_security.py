import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import rattle_audit as ra


class TestPinning(unittest.TestCase):
    def test_audited_commit_is_full_sha(self):
        self.assertEqual(ra.AUDITED_COMMIT,
                         "3237c1496bb7566637d2bacf51c67d8c984d4e56")

    def test_verify_pinned_head_accepts_and_rejects(self):
        with mock.patch.object(ra.subprocess, "check_output",
                               return_value=ra.AUDITED_COMMIT + "\n"):
            self.assertEqual(ra.verify_pinned_head(Path("/x")), ra.AUDITED_COMMIT)
        with mock.patch.object(ra.subprocess, "check_output",
                               return_value="0" * 40 + "\n"):
            with self.assertRaises(SystemExit):
                ra.verify_pinned_head(Path("/x"))

    def test_shell_extractor_is_pinned_not_main(self):
        sh = (Path(__file__).resolve().parent.parent
              / "rattle_skill_extractor.sh").read_text()
        self.assertIn(ra.AUDITED_COMMIT, sh)
        self.assertNotIn("rattle/main/skills", sh)


class TestCappedReads(unittest.TestCase):
    def test_reads_small_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.rt"
            p.write_text("requires { true }\n")
            self.assertIn("requires", ra.read_text_capped(p))

    def test_skips_symlink_and_oversized(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "secret.txt"
            target.write_text("secret")
            link = Path(tmp) / "link.rt"
            os.symlink(target, link)
            self.assertIsNone(ra.read_text_capped(link))
            big = Path(tmp) / "big.rt"
            with big.open("wb") as fh:
                fh.truncate(ra.MAX_FILE_BYTES + 1)
            self.assertIsNone(ra.read_text_capped(big))

    def test_skips_non_regular(self):
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "pipe.rt"
            os.mkfifo(fifo)
            self.assertIsNone(ra.read_text_capped(fifo))


class TestMarkdownEscape(unittest.TestCase):
    def test_escapes_pipe_backtick_brackets_newlines(self):
        out = ra.md_escape("evil|name`x`[link](http://x)\nnext")
        self.assertNotIn("\n", out)
        self.assertIn(r"\|", out)
        self.assertIn(r"\`", out)
        self.assertIn(r"\[link\]", out)

    def test_report_escapes_subject_and_example_names(self):
        data = {
            "git": {"commit": "abc|def", "date": "2026", "subject": "x|y\nz"},
            "components": {n: {"files": 0, "total_lines": 0, "top_extensions": {}}
                           for n in ("rattle", "antt", "x86-model", "skills")},
            "rattle_source": {"files": 0, "total_lines": 0,
                              "files_with_contracts": 0, "requires_clauses": 0,
                              "ensures_clauses": 0, "total_attrs": 0,
                              "unsafe_blocks": 0},
            "derived_ratios": {"pct_rt_files_with_contracts": 0,
                               "contracts_per_1k_rt_lines": 0,
                               "rattle_proof_and_lemma_to_rt_line_ratio": 0},
            "rattle_antt_split": {},
            "antt_global": {"files": 0, "total_lines": 0, "type_signatures": 0,
                            "data_decls": 0, "unfolding_directives": 0},
            "bazel_verification_gates": {"build_files": 0,
                                         "proved_false_targets": 0,
                                         "axiom_opt_ins": 0},
            "examples": {"bad|ex`ample": {"rt_lines": 1, "antt_lines": 1,
                                           "requires": 0, "ensures": 0,
                                           "unsafe": 0}},
        }
        md = ra.to_markdown(data)
        self.assertIn(r"x\|y z", md)
        self.assertIn(r"bad\|ex\`ample", md)


if __name__ == "__main__":
    unittest.main()
