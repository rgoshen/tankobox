#!/usr/bin/env bash
# Builds the image and checks it as someone running it would. Needs Docker, bash and python3.
# Everything it makes is named tankobox-e2e-* and removed at the end.
#
#   TANKOBOX_IMAGE     test this image instead of building one
#   TANKOBOX_PLATFORM  build and run for another processor, such as linux/amd64
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RUN=tankobox-e2e-$$
IMAGE=${TANKOBOX_IMAGE:-$RUN:test}
WORK=$(mktemp -d "${TMPDIR:-/tmp}/tankobox-e2e.XXXXXX")
export CLIENT_STATE="$WORK/client.json"
export CLIENT_PASSWORD
CLIENT_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(12))')
PLATFORM_ARGS=()
if [ -n "${TANKOBOX_PLATFORM:-}" ]; then
  export DOCKER_DEFAULT_PLATFORM=$TANKOBOX_PLATFORM
  PLATFORM_ARGS=(--platform "$TANKOBOX_PLATFORM")
fi
LIMITS=(--memory 3g --cpus 4)
say() { printf '\n== %s\n' "$*"; }
fail() {
  printf 'FAILED: %s\n' "$*" >&2
  exit 1
}

cleanup() {
  status=$?
  containers=$(docker ps -aq --filter "name=^$RUN-")
  if [ "$status" -ne 0 ]; then
    for container in $containers; do
      printf '\n--- log of %s ---\n' "$(docker inspect -f '{{.Name}}' "$container")" >&2
      docker logs --tail 80 "$container" >&2 || true
    done
  fi
  # shellcheck disable=SC2086 # one word for each container
  [ -z "$containers" ] || docker rm -f $containers >/dev/null
  docker volume rm -f "$RUN-config" >/dev/null
  if [ -z "${TANKOBOX_IMAGE:-}" ]; then docker image rm -f "$IMAGE" >/dev/null 2>&1 || true; fi
  chmod -R u+w "$WORK" && rm -rf "$WORK"
  [ "$status" -eq 0 ] && printf '\nPASSED in %s s\n' "$SECONDS"
  exit "$status"
}
trap cleanup EXIT

client() { python3 "$ROOT/tests/e2e/client.py" "$@"; }
now() { python3 -c 'import time; print(time.time())'; }
since() { python3 -c "print(round($(now) - $1, 1))"; }

# The files and folders of each library, with what would show that one had been touched.
manifest() {
  python3 - "$@" <<'PY'
import hashlib, pathlib, sys
for root in map(pathlib.Path, sys.argv[1:]):
    for path in [root, *sorted(root.rglob("*"))]:
        stat = path.lstat()
        # Adding a library makes and removes a test file in its folder, which changes its time.
        changed = "-" if path == root else stat.st_mtime_ns
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "-"
        print(path, stat.st_mode, stat.st_uid, stat.st_gid, changed, digest)
PY
}

# Starts a container and notes the port Docker chose for it.
start() {
  name=$1
  shift
  docker run -d --name "$name" "${LIMITS[@]}" -p 127.0.0.1::8080 "$@" \
    "$IMAGE" >/dev/null
  client port "$(docker port "$name" 8080/tcp | head -1 | sed 's/.*://')"
}

healthy() {
  local state deadline=$((SECONDS + 180))
  while true; do
    state=$(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$1")
    case $state in
      "running healthy") return ;;
      "running starting") ;;
      *) fail "$1 is $state" ;;
    esac
    [ "$SECONDS" -lt "$deadline" ] || fail "$1 did not become healthy"
    sleep 1
  done
}

logged() {
  local deadline=$((SECONDS + 60))
  until docker logs "$1" 2>&1 | grep -F -- "$2" >/dev/null; do
    [ "$SECONDS" -lt "$deadline" ] || fail "$1 never logged: $2"
    sleep 1
  done
}

# "uid gid groups capabilities no-new-privileges pid command" for the processes of a
# container, leaving out those that ``docker exec`` started. A uid or gid is "mixed" unless the
# process's real, effective, saved and file ones are all the same.
processes() {
  docker exec -i "$1" python - <<'PY'
import os

def read(pid, name):
    with open(f"/proc/{pid}/{name}") as file:
        return file.read()

def status(pid):
    return dict(line.split(":", 1) for line in read(pid, "status").splitlines())

def ours(pid):
    while pid > 1:
        pid = int(status(pid)["PPid"])
    return pid == 1

def one(values):
    return values.split()[0] if len(set(values.split())) == 1 else "mixed"

for pid in sorted(int(name) for name in os.listdir("/proc") if name.isdigit()):
    try:
        if not ours(pid):
            continue
        said, command = status(pid), read(pid, "cmdline").replace("\0", " ")
    except OSError:
        continue
    held = any(int(said[name], 16) for name in ("CapInh", "CapPrm", "CapEff", "CapAmb"))
    print(one(said["Uid"]), one(said["Gid"]), ",".join(said["Groups"].split()) or "-",
          "capabilities" if held else "none", said["NoNewPrivs"].strip(), pid, command)
PY
}

# only_as <container> <uid> <gid> [no-new-privileges]
only_as() {
  local listed
  listed=$(processes "$1")
  echo "$listed"
  [ "$(echo "$listed" | wc -l)" -ge 4 ] || fail "expected tini, serve, web and worker"
  echo "$listed" | awk -v uid="$2" -v gid="$3" -v nnp="${4:-1}" \
    '$1 != uid || $2 != gid || ($3 != "-" && $3 != gid) || $4 != "none" || $5 != nnp {exit 1}' ||
    fail "a process is not $2:$3, is in another group, has capabilities or can gain them"
}

owned_by() {
  local wrong
  wrong=$(docker exec "$1" find /config '(' ! -user "$2" -o ! -group "$3" ')')
  [ -z "$wrong" ] || fail "not owned by $2:$3: $wrong"
}

# ``reset-password`` asks on a terminal, so it is given one inside the container.
# reset_password <container> [options of docker exec]
reset_password() {
  local new container=$1
  shift
  new=$(python3 -c 'import secrets; print(secrets.token_hex(12))')
  docker exec -i -e NEW_PASSWORD="$new" "$@" "$container" python - <<'PY'
import os, pty, sys
pid, terminal = pty.fork()
if pid == 0:
    os.execvp("tankobox", ["tankobox", "reset-password"])
said = b""
def until(text):
    global said
    while text not in said:
        said += os.read(terminal, 1024)
try:
    for prompt in (b"New password:", b"The same again:"):
        until(prompt)
        os.write(terminal, os.environ["NEW_PASSWORD"].encode() + b"\n")
        said = b""
    until(b"signed out")
except OSError:
    pass
print(said.decode().strip())
sys.exit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
PY
  client signed-out
  client login 401
  CLIENT_PASSWORD=$new
  client login
}

if [ -z "${TANKOBOX_IMAGE:-}" ]; then
  say "build the image"
  docker buildx build --load ${PLATFORM_ARGS[@]+"${PLATFORM_ARGS[@]}"} -t "$IMAGE" \
    --build-arg VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/pyproject.toml")" \
    --build-arg REVISION="$(git -C "$ROOT" rev-parse HEAD)" "$ROOT"
fi

# What reaches the builder, listed by copying all of it out again.
context() {
  printf 'FROM scratch\nCOPY . /context\n' |
    docker buildx build -q -f - -o "type=tar,dest=$WORK/context.tar" "$1" >/dev/null
  tar -tf "$WORK/context.tar" | sed -n 's|^context/||p' | grep -v -e '/$' -e '^$' | sort
}

say "private and unneeded files stay out of the build context"
canary="$WORK/canary"
kept="pyproject.toml src/tankobox/a.py web/src/a.tsx"
left="data/a.cbz spikes/a .env .env.local web/.env web/.env.local .git/config .superpowers/a
  tests/a.py docs/a.md web/node_modules/a web/dist/a web/src/a.test.tsx web/src/test/a.ts
  src/tankobox/__pycache__/a.pyc src/tankobox/.env migrations/.DS_Store"
for file in $kept $left; do
  mkdir -p "$canary/$(dirname "$file")"
  echo canary >"$canary/$file"
done
cp "$ROOT/.dockerignore" "$canary/"
[ "$(context "$canary" | tr '\n' ' ')" = "$kept " ] ||
  fail "the context of the canaries is: $(context "$canary" | tr '\n' ' ')"
# And the repository itself. Only the folders are ever printed, never a file's name.
listed=$(context "$ROOT")
private='^(data|spikes|tests|docs|\.git|\.superpowers)/|(^|/)(\.env|node_modules|__pycache__)'
if echo "$listed" | grep -E "$private" >/dev/null; then fail "private files are in the build context"; fi
echo "$(echo "$listed" | wc -l | tr -d ' ') files in the context, under:"
echo "$listed" | cut -d/ -f1 | sort -u | tr '\n' ' '

say "nothing private, secret or only for building is in the image"
docker image save "$IMAGE" -o "$WORK/image.tar"
python3 - "$WORK/image.tar" <<'PY'
import json, re, sys, tarfile
bad = re.compile(
    r"(^|/)(\.git|\.superpowers)(/|$)|(^|/)\.env(\.[^/]*)?$|^app/(data|tests|spikes|src)/"
    r"|\.(cbz|cbr|cb7)$|(^|/)bin/(uv|node|pnpm|gcc)$|node_modules"
)
with tarfile.open(sys.argv[1]) as image:
    layers = json.load(image.extractfile("manifest.json"))[0]["Layers"]
    for layer in layers:
        with tarfile.open(fileobj=image.extractfile(layer)) as files:
            found = [name for name in files.getnames() if bad.search(name)]
        if found:
            sys.exit(f"FAILED: in a layer: {found[:10]}")
print(len(layers), "layers checked")
PY
rm "$WORK/image.tar"
# The base image names the key its Python was checked with, which is public.
if docker history --no-trunc --format '{{.CreatedBy}}' "$IMAGE" |
  grep -v GPG_KEY | grep -iE 'password|secret|token|api_?key' >/dev/null; then
  fail "the image's history names a secret"
fi

say "help and mistakes need no configuration"
docker run --rm --name "$RUN-help" "$IMAGE" tankobox --help | grep reset-password >/dev/null
status=0
docker run --rm --name "$RUN-help" "$IMAGE" tankobox shred >/dev/null 2>&1 || status=$?
[ "$status" = 2 ] || fail "an unknown command exited with $status"
for setting in PUID=0 PGID=0 PUID=abc PGID=-1 PUID=4294967295; do
  if output=$(docker run --rm --name "$RUN-refused" -e "$setting" "$IMAGE" 2>&1); then
    fail "$setting was accepted"
  fi
  echo "$output" | grep "must each be a number" >/dev/null || fail "$setting: $output"
done
echo "PUID and PGID of root, or not a number, are refused"

say "make invented comics"
mkdir "$WORK/library"
docker run --rm --name "$RUN-make" "${LIMITS[@]}" --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$ROOT/tests:/tests:ro" -v "$WORK/library:/out" --entrypoint python "$IMAGE" \
  /tests/e2e/make_library.py /tests /out
chmod -R a+rX "$WORK"
libraries="$WORK/library"
manifest "$libraries/comics" "$libraries/manga" >"$WORK/before"
MOUNTS=(-v "$RUN-config:/config" -v "$libraries/comics:/libraries/comics"
  -v "$libraries/manga:/libraries/manga:ro"
  -e PUID=1234 -e PGID=2345 -e TZ=Asia/Tokyo)

say "first start"
began=$(now)
start "$RUN-main" "${MOUNTS[@]}"
healthy "$RUN-main"
echo "healthy $(since "$began") s after docker run"
logged "$RUN-main" "Setup code: "
client setup "$(docker logs "$RUN-main" 2>&1 | sed -n 's/.*Setup code: \([^"]*\)".*/\1/p' | tail -1)"
client web-app
client folders comics manga

say "comics of every kind are scanned and served"
client add Comics comics comics
client add Manga manga manga
client scanned Comics 4
client scanned Manga 1
client images Comics 800
client images Manga 800

say "no process is root, or can become it"
only_as "$RUN-main" 1234 2345

say "reset-password through docker exec"
reset_password "$RUN-main"
owned_by "$RUN-main" 1234 2345
echo "the database's files are still the server's"
# Another user may not, and is told whom to run it as, even where it can't look inside /config.
for mode in 700 755; do
  docker exec --user 1234 "$RUN-main" chmod "$mode" /config
  if said=$(docker exec --user 999 "$RUN-main" tankobox reset-password 2>&1); then
    fail "user 999 was let reset the password"
  fi
  echo "$said" | grep -- ': docker exec -it --user 1234:2345 tankobox tankobox reset-password$' \
    >/dev/null || fail "user 999, /config $mode: $said"
  if echo "$said" | grep Traceback >/dev/null; then fail "user 999 got a traceback"; fi
done
echo "another user is told to run it as 1234:2345"
# And what it says to type works, and leaves the files as they were.
reset_password "$RUN-main" --user 1234:2345
owned_by "$RUN-main" 1234 2345

say "covers and pages copied into /config as root are given back"
docker rm -f "$RUN-main" >/dev/null
docker run --rm --name "$RUN-copy" -v "$RUN-config:/config" --entrypoint sh "$IMAGE" -c '
  set -e
  for folder in /config/thumbnails/* /config/cache/pages/*; do
    [ -d "$folder" ]
    chown -R 0:0 "$folder"
  done'
start "$RUN-restored" "${MOUNTS[@]}"
healthy "$RUN-restored"
owned_by "$RUN-restored" 1234 2345
echo "given back"
docker rm -f "$RUN-restored" >/dev/null

say "no library file was changed"
manifest "$libraries/comics" "$libraries/manga" | diff "$WORK/before" - ||
  fail "a library changed"
