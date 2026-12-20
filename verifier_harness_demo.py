#!/usr/bin/env python3
"""
verifier_harness_demo.py — From Unit-Test Plausibility to Rattle-Style Contract Verification
(Plus a runnable demonstration of Rattle's Stack-Overflow Threat-Model Caveat).

Zero third-party dependencies (Python 3.9+ stdlib only).

Demonstrates four stages:
  1. Unit tests pass on plausible agent-generated LZ77 copy_back + u16 ring-buffer indexing.
  2. Contract-guided verification (Rattle-style requires/ensures) catches subtle overlap
     and integer wraparound counterexamples immediately.
  3. Verified repair satisfies the exact contract over the entire bounded domain.
  4. Rattle's Threat-Model Subtlety: a function whose contract is formally valid
     (modulo resource exhaustion) can still abort via stack overflow at runtime —
     showing why Rattle's THREAT_MODEL.md explicitly warns:
     "a program that overflows its stack immediately satisfies any contract,
      so you still need to run it to know that it makes progress."
"""

from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass
from typing import Callable, Optional


# ---------------------------------------------------------------------------
# Reference Specification ("twin" model in Rattle/AnTT terminology)
# ---------------------------------------------------------------------------

def twin_copy_back(out: list[int], distance: int, length: int) -> list[int]:
    """
    Reference specification of RFC 1951 DEFLATE LZ77 copy_back.
    Copies `length` bytes starting `distance` bytes back from the end of `out`.
    Crucially, when distance < length, newly written bytes become part of the source
    (run-length repetition), which naive slice-copy implementations get wrong!
    """
    res = list(out)
    for _ in range(length):
        res.append(res[-distance])
    return res


# ---------------------------------------------------------------------------
# Candidate 1: Plausible agent-generated "fast" implementation (BUGGY!)
# ---------------------------------------------------------------------------

def agent_fast_copy_back_buggy(out: list[int], distance: int, length: int) -> list[int]:
    """
    Plausible optimization an LLM writes: avoid the byte-by-byte loop by slicing.
    Passes every test where distance >= length, but silently corrupts output
    whenever distance < length (overlapping LZ77 RLE matches).
    """
    res = list(out)
    start = len(res) - distance
    chunk = res[start : start + length]
    res.extend(chunk)
    return res


# ---------------------------------------------------------------------------
# Candidate 2: Verified repair (handles overlapping matches + chunk doubling)
# ---------------------------------------------------------------------------

def agent_fast_copy_back_verified(out: list[int], distance: int, length: int) -> list[int]:
    """
    Repaired fast implementation: uses slice doubling when distance < length,
    matching twin_copy_back byte-for-byte for all valid (out, distance, length).
    """
    res = list(out)
    remaining = length
    while remaining > 0:
        avail = min(distance, remaining)
        start = len(res) - distance
        res.extend(res[start : start + avail])
        remaining -= avail
    return res


# ---------------------------------------------------------------------------
# Stage 1: Typical Unit-Test Suite (Plausibility Gate)
# ---------------------------------------------------------------------------

def run_unit_tests(impl: Callable[[list[int], int, int], list[int]]) -> tuple[int, int]:
    cases = [
        ([10, 20, 30, 40], 4, 2),
        ([1, 2, 3, 4, 5], 3, 3),
        ([65, 66, 67, 68], 2, 2),
        ([9, 8, 7, 6, 5, 4], 5, 4),
        ([100, 101], 2, 1),
    ]
    passed = 0
    for buf, dist, length in cases:
        if impl(buf, dist, length) == twin_copy_back(buf, dist, length):
            passed += 1
    return passed, len(cases)


# ---------------------------------------------------------------------------
# Stage 2 & 3: Rattle-Style Contract Verifier (requires / ensures)
# ---------------------------------------------------------------------------

@dataclass
class ContractResult:
    verified: bool
    checked_states: int
    counterexample: Optional[dict] = None


def verify_copy_back_contract(
    impl: Callable[[list[int], int, int], list[int]],
    max_buf_len: int = 8,
    max_copy_len: int = 8,
) -> ContractResult:
    """
    Exhaustively checks the Rattle-style contract over all bounded inputs:
      requires { 1 <= distance && distance <= out.len() && length >= 0 }
      ensures  { result == twin_copy_back(out, distance, length) }
    """
    checked = 0
    # Distinct byte values [1..buf_len] make every position uniquely distinguishable
    # (by parametricity / data independence, this covers all byte alphabets).
    for buf_len in range(1, max_buf_len + 1):
        buf = list(range(1, buf_len + 1))
        for distance in range(1, buf_len + 1):
            for length in range(0, max_copy_len + 1):
                # requires clause
                assert 1 <= distance <= len(buf) and length >= 0
                checked += 1
                got = impl(buf, distance, length)
                expected = twin_copy_back(buf, distance, length)
                # ensures clause
                if got != expected:
                    return ContractResult(
                        verified=False,
                        checked_states=checked,
                        counterexample={
                            "out": buf,
                            "distance": distance,
                            "length": length,
                            "expected": expected,
                            "got": got,
                        },
                    )
    return ContractResult(verified=True, checked_states=checked)


# ---------------------------------------------------------------------------
# Stage 4: Rattle's Threat-Model Subtlety — Stack Overflow Vacuous Satisfaction
# ---------------------------------------------------------------------------

def verified_recursive_sum(n: int) -> int:
    """
    Contract:
      requires { n >= 0 }
      ensures  { result == n * (n + 1) // 2 }

    Under Rattle's backend theorem (see rattle/docs/THREAT_MODEL.md),
    a stack overflow is permitted at any call site. A function that
    overflows the stack never returns a wrong value, so it vacuously
    satisfies its postcondition — even though it aborts before making progress.
    """
    if n == 0:
        return 0
    return n + verified_recursive_sum(n - 1)


def main() -> None:
    print("=== Stage 1: Unit Tests (Plausibility Gate) ===")
    p1, t1 = run_unit_tests(agent_fast_copy_back_buggy)
    print(f"  agent_fast_copy_back_buggy:    {p1}/{t1} unit tests passed (LOOKS SHIPPABLE!)")

    print("\n=== Stage 2: Rattle-Style Contract Verification (requires / ensures) ===")
    res_buggy = verify_copy_back_contract(agent_fast_copy_back_buggy)
    print(f"  agent_fast_copy_back_buggy:    verified={res_buggy.verified} (checked {res_buggy.checked_states} states)")
    if res_buggy.counterexample:
        ce = res_buggy.counterexample
        print(f"  Minimal counterexample found:  out={ce['out']}, distance={ce['distance']}, length={ce['length']}")
        print(f"    expected (twin): {ce['expected']}")
        print(f"    got (buggy):     {ce['got']}")

    print("\n=== Stage 3: Verified Repair ===")
    res_fixed = verify_copy_back_contract(agent_fast_copy_back_verified)
    print(f"  agent_fast_copy_back_verified: verified={res_fixed.verified} (exhaustively checked {res_fixed.checked_states} states, 0 counterexamples)")

    print("\n=== Stage 4: Rattle Threat-Model Subtlety (Stack Overflow) ===")
    small_ok = all(verified_recursive_sum(k) == k * (k + 1) // 2 for k in range(50))
    print(f"  verified_recursive_sum(0..49) matches n*(n+1)//2: {small_ok}")
    old_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(200)
    try:
        verified_recursive_sum(500)
    except RecursionError:
        print("  verified_recursive_sum(500) -> ABORTED (Stack Overflow / RecursionError)!")
        print("  Takeaway (rattle/docs/THREAT_MODEL.md): No wrong value was returned, so the")
        print("  postcondition is vacuously satisfied — you STILL must run binaries to verify progress.")
    finally:
        sys.setrecursionlimit(old_limit)


if __name__ == "__main__":
    main()
