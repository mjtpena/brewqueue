#!/usr/bin/env bash
# Make a standalone BrewQueue repository from the brewqueue/ folder of the
# manuscript repository, ready to publish. It never pushes anything.
#
#   scripts/split_repo.sh <new-empty-dir>                 # fresh history (recommended)
#   scripts/split_repo.sh <new-empty-dir> --keep-history  # only brewqueue/'s own history
#   scripts/split_repo.sh <new-empty-dir> --ref v1.0      # split a tag or commit, not HEAD
#
# Fresh history is the default because old commits can hold things that must
# not go public (local paths in early eval transcripts, commit metadata). Only
# committed files are copied: commit or stash your work first.
set -euo pipefail

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

dest="" keep_history=0 ref="HEAD"
while [ $# -gt 0 ]; do
  case "$1" in
    --keep-history) keep_history=1 ;;
    --ref) shift; ref="${1:?--ref needs a value}" ;;
    -h|--help) usage ;;
    -*) echo "Unknown option: $1" >&2; usage ;;
    *) [ -z "$dest" ] && dest="$1" || usage ;;
  esac
  shift
done
[ -n "$dest" ] || usage

here="$(cd "$(dirname "$0")/.." && pwd -P)"
top="$(git -C "$here" rev-parse --show-toplevel)"
prefix="$(git -C "$here" rev-parse --show-prefix)"
prefix="${prefix%/}"
if [ -z "$prefix" ]; then
  echo "brewqueue/ is already the root of its repository; nothing to split." >&2
  exit 1
fi
if [ -e "$dest" ] && [ -n "$(ls -A "$dest" 2>/dev/null)" ]; then
  echo "Destination $dest exists and is not empty." >&2
  exit 1
fi
git -C "$top" rev-parse --verify --quiet "$ref^{commit}" >/dev/null ||
  { echo "Unknown ref: $ref" >&2; exit 1; }
if [ -n "$(git -C "$top" status --porcelain -- "$prefix")" ]; then
  echo "Note: $prefix/ has uncommitted changes; they are NOT included (only $ref is)." >&2
fi

mkdir -p "$dest"
dest="$(cd "$dest" && pwd -P)"

if [ "$keep_history" -eq 0 ]; then
  git -C "$top" archive --format=tar "$ref:$prefix" | tar -x -C "$dest"
  git -C "$dest" init -q -b main
  git -C "$dest" add -A
  git -C "$dest" commit -q -m "BrewQueue: companion code for The Autonomous Engineer" \
    -m "Split from $prefix/ at $(git -C "$top" rev-parse --short "$ref")."
elif git filter-repo --version >/dev/null 2>&1; then
  git clone -q --no-local --single-branch --branch "$(git -C "$top" rev-parse --abbrev-ref HEAD)" "$top" "$dest"
  git -C "$dest" checkout -q --detach "$(git -C "$top" rev-parse "$ref")"
  git -C "$dest" branch -q -f main HEAD && git -C "$dest" checkout -q main
  git -C "$dest" filter-repo --quiet --force --subdirectory-filter "$prefix" --refs main
else
  echo "git filter-repo not found; using git subtree split inside the clone." >&2
  git clone -q --no-local "$top" "$dest"
  split="$(git -C "$dest" subtree split -q --prefix="$prefix" "$(git -C "$top" rev-parse "$ref")")"
  git -C "$dest" checkout -q -B main "$split"
  for b in $(git -C "$dest" for-each-ref --format='%(refname:short)' refs/heads/); do
    [ "$b" = main ] || git -C "$dest" branch -q -D "$b"
  done
  git -C "$dest" tag -l | xargs -r git -C "$dest" tag -d >/dev/null
  git -C "$dest" remote remove origin
  git -C "$dest" reflog expire --expire=now --all
  git -C "$dest" gc -q --prune=now
fi

# Sanity checks: the new root is BrewQueue's, and nothing from the book came along.
for must in AGENTS.md README.md LICENSE api web scripts/verify.py; do
  [ -e "$dest/$must" ] || { echo "Missing $must in $dest" >&2; exit 1; }
done
if git -C "$dest" log --all --name-only --format= | grep -qiE '\.(pdf|docx)$|^book/|^site/'; then
  echo "Book or site files found in the new history; do not publish it." >&2
  exit 1
fi
if [ -n "${HOME:-}" ] && git -C "$dest" grep -qF "$HOME" HEAD -- . 2>/dev/null; then
  echo "Warning: your home directory path appears in the files; check before publishing." >&2
fi

commits="$(git -C "$dest" rev-list --count HEAD)"
cat <<EOF

Created $dest ($commits commit(s) on main). Nothing was pushed.

Next steps (by hand):
  1. Read it once as a stranger would:  cd "$dest" && python scripts/verify.py
  2. Create an EMPTY public repository on GitHub (no README or license), then:
       git -C "$dest" remote add origin git@github.com:<owner>/brewqueue.git
       git -C "$dest" push -u origin main
  3. Tag the version the book prints:   git -C "$dest" tag book-v1 && git -C "$dest" push origin book-v1
  4. Turn on the repository settings in docs/rules/BQ-020.md (ruleset, code owners,
     required checks) and set the owner in .github/CODEOWNERS.
  5. Point the book and the site at the new URL. Keep the manuscript repository private.
EOF
