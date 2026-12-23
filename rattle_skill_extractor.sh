#!/usr/bin/env bash
# rattle_skill_extractor.sh — Check Linux x86-64 hardware prerequisites for Anthropic's Rattle
# and install its two official Agent Skills (antt & rattle) into Claude Code, Cursor, or Codex.
#
# Usage:
#   ./rattle_skill_extractor.sh --check
#   ./rattle_skill_extractor.sh --install claude --repo /path/to/rattle
#   ./rattle_skill_extractor.sh --install cursor --from-github
#   ./rattle_skill_extractor.sh --install custom --repo /path/to/rattle --dest ./my-skills

set -euo pipefail

# Pinned to the audited commit — never fetch skills from a moving branch.
# NOTE: per-file sha256 hashes are omitted: the pinned files could not be
# fetched reliably when this pin was added, so hashes were not invented.
# The commit pin itself is the integrity anchor (Git object identity).
PINNED_COMMIT="3237c1496bb7566637d2bacf51c67d8c984d4e56"
RAW_BASE="https://raw.githubusercontent.com/anthropics/rattle/${PINNED_COMMIT}/skills"
SKILL_FILES=(
  "antt/SKILL.md"
  "rattle/SKILL.md"
  "rattle/references/errors.md"
  "rattle/references/large.md"
  "rattle/references/lemmas.md"
)

MODE="check"
TARGET=""
REPO_DIR=""
DEST_DIR=""
FROM_GITHUB=0

usage() {
  cat <<'EOF'
rattle_skill_extractor.sh — Rattle Hardware Readiness Check & Agent Skill Installer

Modes:
  --check                       Check OS, CPU (x86-64 / AVX2 / AVX-512), RAM, Disk, gcc, bazel, rustup
  --install <claude|cursor|codex|custom>
                                Install Anthropic's official 'rattle' and 'antt' Agent Skills

Options:
  --repo <path>                 Copy skills from a local anthropics/rattle checkout
  --from-github                 Fetch skills directly from raw.githubusercontent.com/anthropics/rattle
  --dest <dir>                  Override destination directory (required for --install custom)
  -h, --help                    Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check) MODE="check"; shift ;;
    --install) MODE="install"; TARGET="${2:-}"; shift 2 ;;
    --repo) REPO_DIR="${2:-}"; shift 2 ;;
    --from-github) FROM_GITHUB=1; shift ;;
    --dest) DEST_DIR="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

pass() { printf "  [PASS] %s\n" "$1"; }
warn() { printf "  [WARN] %s\n" "$1"; }
fail() { printf "  [FAIL] %s\n" "$1"; }

check_prereqs() {
  echo "=== Anthropic Rattle — Machine Readiness Check ==="
  echo "Requirements source: anthropics/rattle/rattle/README.md"
  echo ""

  local os arch
  os="$(uname -s)"
  arch="$(uname -m)"

  if [[ "$os" == "Linux" && "$arch" == "x86_64" ]]; then
    pass "OS/Arch: $os $arch (required: x86-64 Linux)"
  else
    fail "OS/Arch: $os $arch (Rattle only supports x86-64 Linux)"
  fi

  if [[ -r /proc/cpuinfo ]]; then
    if grep -qE '\bavx2\b' /proc/cpuinfo; then
      pass "CPU flag: avx2 present (required for Rattle)"
    else
      fail "CPU flag: avx2 NOT detected (required for Rattle)"
    fi
    if grep -qE '\bavx512f\b' /proc/cpuinfo; then
      pass "CPU flag: avx512f present (enables verified zlib inline AVX-512 variant)"
    else
      warn "CPU flag: avx512f not detected (zlib faster/lean-zip variants work; assembly variant requires AVX-512)"
    fi
  else
    warn "Cannot read /proc/cpuinfo to inspect AVX2/AVX-512 flags"
  fi

  if [[ -r /proc/meminfo ]]; then
    local mem_kb mem_gib
    mem_kb="$(awk '/MemTotal:/ {print $2}' /proc/meminfo)"
    mem_gib="$(( mem_kb / 1024 / 1024 ))"
    if (( mem_gib >= 32 )); then
      pass "RAM: ${mem_gib} GiB (meets 32 GiB full 4-6h bootstrap/test recommendation)"
    elif (( mem_gib >= 16 )); then
      warn "RAM: ${mem_gib} GiB (meets 16 GiB minimum to run Rattle, below 32 GiB for full bootstrap/tests)"
    else
      fail "RAM: ${mem_gib} GiB (minimum 16 GiB to run Rattle, 32 GiB for bootstrap/tests)"
    fi
  fi

  local avail_gb
  avail_gb="$(df -BG . | awk 'NR==2 {gsub(/G/, "", $4); print $4}')"
  if (( avail_gb >= 100 )); then
    pass "Disk free (current FS): ${avail_gb} GB (meets 100 GB full test suite recommendation)"
  elif (( avail_gb >= 10 )); then
    warn "Disk free (current FS): ${avail_gb} GB (meets 10 GB minimum, below 100 GB for full test suite)"
  else
    fail "Disk free (current FS): ${avail_gb} GB (minimum ~10 GB, 100 GB for full test suite)"
  fi

  for tool in gcc bazel rustup git; do
    if command -v "$tool" >/dev/null 2>&1; then
      local ver
      ver="$("$tool" --version 2>/dev/null | head -n 1 || echo installed)"
      pass "Tool '$tool': $ver"
    else
      if [[ "$tool" == "rustup" ]]; then
        warn "Tool '$tool': not found (needed for building AnTT / bootstrapping from source)"
      else
        fail "Tool '$tool': not found (required by Rattle build)"
      fi
    fi
  done
}

install_skills() {
  if [[ -z "$DEST_DIR" ]]; then
    case "$TARGET" in
      claude) DEST_DIR="${HOME}/.claude/skills" ;;
      cursor) DEST_DIR="${HOME}/.cursor/skills" ;;
      codex)  DEST_DIR="${HOME}/.codex/skills" ;;
      custom) echo "Error: --dest DIR is required with --install custom" >&2; exit 2 ;;
      *) echo "Error: unknown target '$TARGET' (use claude|cursor|codex|custom)" >&2; exit 2 ;;
    esac
  fi

  echo "Installing Anthropic's official Rattle + AnTT Agent Skills to: $DEST_DIR"
  mkdir -p "$DEST_DIR"

  if [[ -n "$REPO_DIR" ]]; then
    if [[ ! -d "$REPO_DIR/skills/rattle" || ! -d "$REPO_DIR/skills/antt" ]]; then
      echo "Error: $REPO_DIR/skills/{rattle,antt} not found" >&2
      exit 1
    fi
    if git -C "$REPO_DIR" rev-parse HEAD >/dev/null 2>&1; then
      local_head="$(git -C "$REPO_DIR" rev-parse HEAD)"
      if [[ "$local_head" != "$PINNED_COMMIT" ]]; then
        echo "Error: $REPO_DIR HEAD is $local_head, not pinned commit $PINNED_COMMIT" >&2
        exit 1
      fi
    else
      echo "Warning: $REPO_DIR is not a git checkout; cannot verify pinned commit" >&2
    fi
    cp -R "$REPO_DIR/skills/rattle" "$DEST_DIR/"
    cp -R "$REPO_DIR/skills/antt" "$DEST_DIR/"
    echo "Copied local skills from $REPO_DIR/skills -> $DEST_DIR"
  elif [[ "$FROM_GITHUB" -eq 1 ]]; then
    for rel in "${SKILL_FILES[@]}"; do
      mkdir -p "$DEST_DIR/$(dirname "$rel")"
      curl -fsSL "$RAW_BASE/$rel" -o "$DEST_DIR/$rel"
      echo "  Downloaded $rel"
    done
  else
    echo "Error: specify --repo <local-rattle-checkout> or --from-github" >&2
    exit 2
  fi

  echo ""
  echo "Installed skill files:"
  find "$DEST_DIR/rattle" "$DEST_DIR/antt" -type f | sort | sed 's/^/  - /'
  echo ""
  echo "Reminder from anthropics/rattle/skills/rattle/SKILL.md:"
  echo "  Never get a pass by weakening a contract, strengthening a requires, or adding proved = False."
}

if [[ "$MODE" == "check" ]]; then
  check_prereqs
else
  install_skills
fi
