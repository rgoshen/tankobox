#!/bin/sh
# Started as root, it gives /config to PUID:PGID and then becomes that user, keeping nothing of
# root. Started as another user, with "docker run --user", it only starts the command.
set -eu

# Takes the words of a fixed message, never a value from outside, which could break the line.
log() {
  printf '{"level": "%s", "logger": "entrypoint", "message": "%s"}\n' "$1" "$2"
}

# tini passes signals on to the command and reaps what it leaves behind. It runs as the same
# user as the command, so that no capability is needed to signal it.
if [ "$(id -u)" -ne 0 ]; then
  exec tini -- "$@"
fi

PUID=${PUID:-1000}
PGID=${PGID:-1000}
for value in "$PUID" "$PGID"; do
  # Ten digits at most, and below 4294967295, which means "leave it as it is", that is, root.
  case $value in
    *[!0-9]* | ???????????*) value=0 ;;
  esac
  if [ "$value" -eq 0 ] || [ "$value" -ge 4294967295 ]; then
    log ERROR "PUID and PGID must each be a number above 0. Tankobox does not run as root."
    exit 1
  fi
done

# Only what has another owner is changed, links themselves and never what they point at, and
# nothing on a disk mounted inside /config.
give() {
  find "$@" \( ! -user "$PUID" -o ! -group "$PGID" \) -exec chown -h "$PUID:$PGID" {} + ||
    log WARNING "Some of /config could not be given to PUID and PGID."
}

mkdir -p /config 2>/dev/null || true
# The covers and the page cache can hold very many files, so each is only gone through when
# the folder itself, or a folder that files are made in, has another owner: one copied in from a
# backup, say. Contents go first and the folder last, so that a change that was interrupted is
# finished at the next start. A single file with another owner, in folders that have the right
# one, is not looked for: checking every file's owner at each start is left out by choice, to
# keep starting quick on slow disks. README.md says what to do.
give_large() {
  # $2 is how deep those folders are: thumbnails/ab, and cache/pages/<comic>.
  if [ -d "$1" ] && [ -n "$(find "$1" -xdev -maxdepth "$2" -type d \
    \( ! -user "$PUID" -o ! -group "$PGID" \) -print -quit)" ]; then
    give "$1" -xdev -depth
  fi
}
give_large /config/thumbnails 1
give_large /config/cache 2
give /config -xdev \( -path /config/thumbnails -o -path /config/cache \) -prune -o

exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups --inh-caps=-all --no-new-privs \
  -- tini -- "$@"
