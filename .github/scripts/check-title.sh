#!/usr/bin/env bash
# Checks that a pull request's title is a Conventional Commit, as cliff.toml makes the changelog and
# the next version from it.
#
#   check-title.sh TITLE
set -euo pipefail

title=$1

types='feat|fix|perf|refactor|docs|test|chore|build|ci'
allowed="^($types)(\([a-z0-9-]+\))?!?: [^[:space:]]([^[:cntrl:]]*[^.[:space:]])?$"

if [[ ! $title =~ $allowed ]]; then
  # %q keeps the title on one line, so that it can't pass GitHub a command of its own.
  printf '::error::The title %q does not fit. Start it with one of %s, as in "feat: show more", with no full stop.\n' \
    "$title" "${types//|/, }"
  exit 1
fi
