#!/usr/bin/env bash
# Moves develop to a published release, so that neither branch is ahead of the other.
#
#   level-develop.sh COMMIT
#
# It ends with 0 if develop then has the release, and with 1 if a pull request must bring it there:
# develop has newer work, or the push was refused.
set -euo pipefail

commit=$1

git fetch --quiet origin +refs/heads/develop:refs/remotes/origin/develop

if git merge-base --is-ancestor "$commit" origin/develop; then
  echo "develop already has the release."
  exit 0
fi
if ! git merge-base --is-ancestor origin/develop "$commit"; then
  echo "develop has work that is newer than the release."
  exit 1
fi
# Never with --force: Git then refuses it if something was merged into develop just now.
if ! git push --quiet origin "$commit:refs/heads/develop"; then
  echo "::warning::develop could not be moved to the release. See CONTRIBUTING.md, 'Let a release move develop'."
  exit 1
fi
echo "develop is now at the release."
