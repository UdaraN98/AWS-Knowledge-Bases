#!/bin/sh
# SessionStart (through stack_status.sh): name the current branch, and say when new work needs a new one.
# Works offline, so it only knows about merges that have been fetched.
cd "${1:-$(dirname "$0")}" 2>/dev/null || exit 0
branch=$(git branch --show-current 2>/dev/null)
[ -n "$branch" ] || exit 0
echo "Branch: $branch"
if [ "$branch" = main ]; then
  echo "Do not work on main: use the start-branch skill before changing files."
  exit 0
fi
git rev-parse -q --verify origin/main >/dev/null || exit 0

if [ "$(git rev-list --count origin/main..HEAD)" = 0 ]; then
  # Nothing of its own: either brand new, or merged with a merge commit and so off main's first-parent line.
  git rev-list --first-parent origin/main | grep -q "$(git rev-parse HEAD)" && exit 0
else
  # A squash merge rewrites the commits, so ask whether merging again would change main at all.
  merged=$(git merge-tree --write-tree origin/main HEAD 2>/dev/null) || exit 0
  [ "$merged" = "$(git rev-parse 'origin/main^{tree}')" ] || exit 0
fi
echo "This branch is already merged into main: use the start-branch skill before starting new work."
