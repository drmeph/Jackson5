#!/usr/bin/env bash
# Jackson5 workflow runner (bash). v1 execution path that does not require Archon.
#
# Required env (set by `harness run`):
#   PROJECT       — project name
#   SPEC_FILE     — absolute path to the input feature spec
#   WORKTREE      — absolute path to the project's git worktree
#   MEMORY_DIR    — absolute path to the memory root
#   OPUS_MODEL    — Claude alias for Architect/Reviewer (default: opus)
#   SONNET_MODEL  — Claude alias for Coder/Tester/Ops (default: sonnet)
#
# CWD when invoked: $WORKTREE.
#
# This is the same DAG as .archon/workflows/jackson5-feature.yaml — keep in sync.

set -euo pipefail

: "${PROJECT:?PROJECT is required}"
: "${SPEC_FILE:?SPEC_FILE is required}"
: "${WORKTREE:?WORKTREE is required}"
: "${OPUS_MODEL:=opus}"
: "${SONNET_MODEL:=sonnet}"

# Resolve repo root from this script's location so we can find .archon/commands/.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMMANDS_DIR="$REPO_ROOT/.archon/commands"

cd "$WORKTREE"
mkdir -p planning

ARCHITECT_PROMPT="$(cat "$COMMANDS_DIR/architect.md")"
CODER_PROMPT="$(cat "$COMMANDS_DIR/coder.md")"
REVIEWER_PROMPT="$(cat "$COMMANDS_DIR/reviewer.md")"
TESTER_PROMPT="$(cat "$COMMANDS_DIR/tester.md")"
OPS_PROMPT="$(cat "$COMMANDS_DIR/ops.md")"

# Common Claude Code flags. We use --append-system-prompt (not --system-prompt)
# so Claude Code's built-in tool-use scaffolding is preserved.
CLAUDE_BASE=(
  claude -p
  --permission-mode acceptEdits
  --add-dir "$WORKTREE"
  --add-dir "$(dirname "$SPEC_FILE")"
)

hr() { printf '\n\033[1;36m%s\033[0m\n' "── $* ──────────────────────────────────"; }
say() { printf '\033[1;33m%s\033[0m\n' "$*"; }

gate() {
  local label="$1" file="$2"
  hr "GATE: $label"
  if [[ -f "$file" ]]; then
    cat "$file"
  else
    say "(no file at $file)"
  fi
  echo
  while true; do
    read -r -p "[$label] approve / request-changes / abort? " ans </dev/tty
    # Lowercase via tr — portable across macOS bash 3.2 and bash 4+.
    ans_lc=$(printf '%s' "$ans" | tr '[:upper:]' '[:lower:]')
    case "$ans_lc" in
      a|approve|y|yes) return 0 ;;
      r|request-changes|c|changes)
        read -r -p "Feedback for the agent (one line): " feedback </dev/tty
        echo "$feedback" > "planning/.${label}.feedback"
        return 10 ;;
      x|abort|n|no) say "Aborted by user."; exit 130 ;;
      *) echo "Please type 'approve', 'request-changes', or 'abort'." ;;
    esac
  done
}

# Reads planning/.${1}.feedback (if present) and emits a prompt suffix that
# scopes the agent: "address ONLY items within your role." The file is NOT
# deleted here — the caller deletes it after the gate iteration succeeds, so
# every loop-back agent sees the same feedback.
gate_feedback_extra() {
  local label="$1" file="planning/.${1}.feedback"
  if [[ -f "$file" ]]; then
    printf '%s\n\n%s\n' \
      $'\n\n── REVIEWER FEEDBACK FROM PREVIOUS ROUND ──' \
      "$(cat "$file")"
    printf '%s\n' \
      "Address ONLY findings that fall within YOUR role's scope. Items outside your scope (other agents' responsibilities) will be handled by them when they run."
  fi
}

run_architect() {
  local extra
  extra=$(gate_feedback_extra gate1)
  hr "ARCHITECT (model: $OPUS_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$OPUS_MODEL" \
    --append-system-prompt "$ARCHITECT_PROMPT" \
    --allowed-tools "Read,Write,Edit,Bash(git log:*),Bash(git diff:*),Bash(ls:*),Bash(find:*)" \
    -- \
    "Read the spec at: $SPEC_FILE

Produce planning/spec.md following your role rules.${extra}"
}

run_coder() {
  local extra
  extra=$(gate_feedback_extra gate2)
  hr "CODER (model: $SONNET_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$SONNET_MODEL" \
    --append-system-prompt "$CODER_PROMPT" \
    --allowed-tools "Read,Write,Edit,Bash" \
    --disallowed-tools "Write(.github/**),Edit(.github/**),Write(Dockerfile),Edit(Dockerfile),Write(docker-compose*),Edit(docker-compose*),Write(tests/**),Edit(tests/**)" \
    -- \
    "Read planning/spec.md and implement the feature per your role rules.${extra}"
}

run_tester_blackbox() {
  local extra
  extra=$(gate_feedback_extra gate2)
  hr "TESTER — black-box (model: $SONNET_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$SONNET_MODEL" \
    --append-system-prompt "$TESTER_PROMPT" \
    --allowed-tools "Read,Write,Edit,Bash" \
    --disallowed-tools "Write(src/**),Edit(src/**),Write(.github/**),Edit(.github/**)" \
    -- \
    "Mode A (black-box). Read planning/spec.md and write API/E2E/component tests in tests/blackbox/.${extra}"
}

run_tester_unit() {
  local extra
  extra=$(gate_feedback_extra gate2)
  hr "TESTER — unit (model: $SONNET_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$SONNET_MODEL" \
    --append-system-prompt "$TESTER_PROMPT" \
    --allowed-tools "Read,Write,Edit,Bash" \
    --disallowed-tools "Write(src/**),Edit(src/**),Write(.github/**),Edit(.github/**)" \
    -- \
    "Mode B (unit). Read planning/spec.md and the latest diff, then write unit tests in tests/unit/. Run the full suite at the end and report results.${extra}"
}

run_reviewer() {
  local extra
  extra=$(gate_feedback_extra gate2)
  hr "REVIEWER (model: $OPUS_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$OPUS_MODEL" \
    --append-system-prompt "$REVIEWER_PROMPT" \
    --allowed-tools "Read,Write(planning/review.md),Bash(git diff:*),Bash(git log:*),Bash(ls:*)" \
    -- \
    "Review the diff and tests against planning/spec.md. Write planning/review.md per your role rules. If feedback from a previous round is shown below, verify the previous findings have been addressed and call out anything still outstanding.${extra}"
}

run_ops() {
  hr "OPS (model: $SONNET_MODEL)"
  "${CLAUDE_BASE[@]}" \
    --model "$SONNET_MODEL" \
    --append-system-prompt "$OPS_PROMPT" \
    --allowed-tools "Read,Write,Edit,Bash" \
    --disallowed-tools "Write(src/**),Edit(src/**),Write(tests/**),Edit(tests/**)" \
    -- \
    "Read planning/spec.md (esp. CI/CD impact) and the diff. Apply minimal infra changes and write planning/deploy-notes.md."
}

# ── DAG execution ────────────────────────────────────────────────────────────

# Stale feedback from a previous (aborted) run could mislead this run. Clear it.
rm -f planning/.gate1.feedback planning/.gate2.feedback planning/.gate3.feedback

# Node 1: Architect (loop until Gate 1 passes)
while true; do
  run_architect
  if gate "gate1" "planning/spec.md"; then
    rm -f planning/.gate1.feedback   # success — clear feedback so next run is clean
    break
  fi
  # Loop: feedback file persists; Architect will read it on the next call.
done

# Nodes 3–5 + Gate 2: implement / test / review, loop until Gate 2 passes.
# On gate-2 rejection, ALL three roles re-run with the feedback in scope.
# Tester (black-box) is included in the loop — earlier versions skipped it.
while true; do
  run_coder &
  CODER_PID=$!
  run_tester_blackbox &
  TESTER_BB_PID=$!
  wait "$CODER_PID"
  wait "$TESTER_BB_PID"

  run_tester_unit          # depends on Coder's diff
  run_reviewer             # depends on all three above

  if gate "gate2" "planning/review.md"; then
    rm -f planning/.gate2.feedback
    break
  fi
  # Loop: feedback persists; coder/testers/reviewer all read it next iteration.
done

# Node 7: Ops
run_ops

# Gate 3: Ops review
gate "gate3" "planning/deploy-notes.md" || {
  say "Gate 3 not approved — aborting before any deploy-affecting merge."
  exit 11
}

hr "WORKFLOW COMPLETE"
echo "Worktree: $WORKTREE"
echo "Outputs:"
echo "  - planning/spec.md           (Architect)"
echo "  - planning/review.md         (Reviewer)"
echo "  - planning/deploy-notes.md   (Ops)"
echo
echo "Memory will be updated next by the harness CLI."
