#!/usr/bin/env bash
set -euo pipefail

# Restore dev plugin state on main after a release tag.
#
# Instead of assuming HEAD~1 has the dev state (which breaks when multiple
# PRs merge between the release swap and Phase 9), walk first-parent history
# to find the most recent commit where the name ended with -dev.
#
# CONTRACT: This script restores dev-state files and stages them. It does
# NOT commit. The caller (Phase 9 in punt_kit.release) re-stamps the
# version in plugin.json (which the historical dev commit reverted along
# with the name) and then creates a single commit with hooks running. If
# this script committed on its own, the re-stamp would land in a separate
# commit that had to be squashed with --amend, and the org bans the
# --no-verify escape hatch that the amend previously used.

REPO_ROOT="$(cd "$(dirname "$0")/.." || exit 1; pwd)"

# Paths below are git pathspecs, so they must stay repo-relative. The
# shippable surface lives under plugin/ (DES-025); this script is copied
# verbatim into every plugin repo and the fleet migrates one repo at a time,
# so resolve the prefix rather than hardcode it. An unresolvable prefix is a
# hard error — restoring nothing would leave main advertising the prod plugin
# name, which is exactly what this script exists to prevent.
PLUGIN_PREFIX=""
PREFIX_FOUND=0
for candidate in "plugin/" ""; do
  if [ -f "${REPO_ROOT}/${candidate}.claude-plugin/plugin.json" ]; then
    PLUGIN_PREFIX="$candidate"
    PREFIX_FOUND=1
    break
  fi
done

if [ "$PREFIX_FOUND" -eq 0 ]; then
  echo "ERROR: no .claude-plugin/plugin.json under ${REPO_ROOT}/plugin or ${REPO_ROOT}" >&2
  exit 1
fi

PLUGIN_JSON="${PLUGIN_PREFIX}.claude-plugin/plugin.json"
COMMANDS_DIR="${PLUGIN_PREFIX}commands/"

# Find the most recent commit where plugin.json contained the dev name.
# Dev plugin names always end with -dev. Inspect every first-parent commit:
# filtering by plugin.json would miss command-only changes made after the last
# manifest edit. First-parent order follows the released branch's snapshots,
# including commands added before a squash-merged production swap.
LOG_OUTPUT="$(git -C "$REPO_ROOT" log --first-parent --format='%H')"
if [ -z "$LOG_OUTPUT" ]; then
  echo "ERROR: No commit history found for ${PLUGIN_JSON} — is the path correct?" >&2
  exit 1
fi

STDERR_FILE="$REPO_ROOT/.tmp/git-show-stderr"
mkdir -p "$(dirname "$STDERR_FILE")"

DEV_COMMIT=""
while IFS= read -r sha; do
  show_output=""
  show_output="$(git -C "$REPO_ROOT" show "${sha}:${PLUGIN_JSON}" 2>"$STDERR_FILE")" && rc=0 || rc=$?
  if [ "$rc" -ne 0 ]; then
    show_stderr="$(cat "$STDERR_FILE")"
    if grep -qE "does not exist|exists on disk, but not in|not a valid object" <<< "$show_stderr"; then
      continue
    fi
    echo "ERROR: git show failed: ${show_stderr}" >&2
    exit 1
  fi
  if grep -q '"name".*-dev"' <<< "$show_output"; then
    DEV_COMMIT="$sha"
    break
  fi
done <<< "$LOG_OUTPUT"

if [ -z "$DEV_COMMIT" ]; then
  echo "ERROR: No commit found with dev plugin name in ${PLUGIN_JSON}" >&2
  exit 1
fi

echo "Restoring dev state from commit ${DEV_COMMIT:0:12}..."

# Only name commands/ when the dev commit actually has it. git checkout aborts
# on a pathspec that matches nothing, and this runs under `set -e` in phase 9 —
# so a plugin that ships only skills or hooks would kill the post-release run
# even though restoring plugin.json alone is the whole job for it.
RESTORE_PATHS=("$PLUGIN_JSON")
# Its own statement: inside `[[ -n "$(...)" ]]` a git failure (a bad commit)
# reads as "no commands/" and restores the manifest alone.
commands_at_dev="$(git -C "$REPO_ROOT" ls-tree "$DEV_COMMIT" -- "$COMMANDS_DIR")" || {
  echo "ERROR: git ls-tree ${DEV_COMMIT} -- ${COMMANDS_DIR} failed in ${REPO_ROOT}" >&2
  exit 1
}
if [[ -n "$commands_at_dev" ]]; then
  RESTORE_PATHS+=("$COMMANDS_DIR")
else
  echo "No ${COMMANDS_DIR} at ${DEV_COMMIT:0:12} — restoring the manifest only"
fi

git -C "$REPO_ROOT" checkout "$DEV_COMMIT" -- "${RESTORE_PATHS[@]}"
git -C "$REPO_ROOT" add "${RESTORE_PATHS[@]}"
# Deliberately no commit — see CONTRACT above. The caller re-stamps the
# version in plugin.json and commits both the restore and the re-stamp
# together, so the commit passes the pre-commit hook and the message
# still carries the CI-skip marker, which spares a push-CI run on main
# after the post-release PR merges. That marker does not affect
# release.yml — that workflow fires on tag push, and the tag is placed in
# phase 5, before this commit exists.
