#!/usr/bin/env bash
# Checks that a pull request comes from a branch named by the rules in CONTRIBUTING.md. Dependabot
# names its own, dependabot/..., which may not go into main: an update reaches it from develop.
#
#   check-branch-name.sh HEAD BASE
set -euo pipefail

head=$1
base=$2

words='[a-z0-9]+([.-][a-z0-9]+)*'
number='(0|[1-9][0-9]*)'
version="$number\.$number\.$number"
# Package names are part of it, with their capitals, underscores and @.
dependabot='dependabot/[A-Za-z0-9._/@-]+'

if [ "$base" = main ]; then
  allowed="^(release|hotfix)/$version$"
  use="release/X.Y.Z or hotfix/X.Y.Z"
else
  allowed="^((feature|bugfix|docs|chore)/$words|(release|hotfix)/$version|$dependabot)$"
  use="feature/, bugfix/, docs/ or chore/ followed by a short name with lowercase letters, digits, hyphens and dots, or release/X.Y.Z or hotfix/X.Y.Z"
fi

if [[ ! $head =~ $allowed ]]; then
  # %q keeps the name on one line, so that it can't pass GitHub a command of its own.
  printf '::error::A pull request to %q can not come from the branch %q. Use %s.\n' "$base" "$head" "$use"
  exit 1
fi
