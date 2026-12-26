#!/usr/bin/env bash
# Checks that a pull request's title is a Conventional Commit, as cliff.toml makes the changelog and
# the next version from it.
#
#   check-title.sh TITLE
set -euo pipefail

title=$1

types='feat|fix|perf|refactor|docs|test|chore|build|ci'
allowed="^($types)(\([a-z0-9-]+\))?!?: [^[:space:]]([^[:cntrl:]]*[^.[:space:]])?$"

# In the changelog, <word> would vanish and @name would notify someone, except as `code`.
# shellcheck disable=SC2016 # The backticks are only text.
plain=$(printf '%s' "$title" | sed 's/`[^`]*`//g')

if [[ ! $title =~ $allowed || $plain == *[\<@]* ]]; then
  # %q keeps the title on one line, so that it can't pass GitHub a command of its own.
  printf '::error::The title %q does not fit. Start it with one of %s, as in "feat: show more", with no full stop, and < or @ only inside backticks.\n' \
    "$title" "${types//|/, }"
  exit 1
fi
