#!/usr/bin/env bash
# Tests in real containers what the program keeps on disk, the subcommands `forget` and `debug`, and one
# message from another server (spec §4, §8.4 to §8.8).
#
# usage: image/state-test.sh IMAGE
set -euo pipefail

image="${1:?usage: $0 IMAGE}"
name="hereabouts-state-$$"
files="$(mktemp -d)"
id=7f3c0a5e9b1d4c628f70a1b2c3d4e5f6
url=http://dashboard.server

finish() {
  local code=$?
  if ((code != 0)); then docker logs "$name" 2>&1 | sed 's/^/  log: /' || true; fi
  docker rm --force "$name" >/dev/null 2>&1 || true
  docker volume rm "$name" >/dev/null 2>&1 || true
  # Docker made some of it, as root, but only empty directories.
  rm -rf "$files" || true
}
trap finish EXIT

failed() {
  echo "$image: $1" >&2
  exit 1
}

# create STATE [OPTION OF docker create]...: a new container, with this text in the file of a new volume.
create() {
  local state="$1"
  shift
  docker rm --force "$name" >/dev/null 2>&1 || true
  docker volume rm "$name" >/dev/null 2>&1 || true
  docker create --name "$name" --publish 127.0.0.1::8080 --volume "$name:/data" \
    --env VIRTUAL_HOST=dashboard.server-a.example.lan --env "PEERS=$url-p.example.lan" "$@" "$image" >/dev/null
  if [[ -n $state ]]; then
    printf '%s\n' "$state" >"$files/new.json"
    docker cp --quiet "$files/new.json" "$name:/data/state.json"
  fi
}

# Puts the text of a file in the container into `text`.
read_file() {
  text="$(docker cp "$name:$1" - | tar -xO)" || failed "there is no $1"
}

read_id() {
  read_file /data/state.json
  [[ $text =~ \"id\":\"([0-9a-f]{32})\" ]] || failed "there is no ID in $text"
  found_id="${BASH_REMATCH[1]}"
}

# forget ADDRESS CODE TEXT: what the subcommand has to return and to say.
forget() {
  local said code=0
  said="$(docker exec "$name" /hereabouts forget "$1" 2>&1)" || code=$?
  [[ $code == "$2" && $said == *"$3"* ]] || failed "forget $1 ended with $code and said: $said"
}

# Waits until the program answers subcommands, or with `healthcheck` until it answers requests.
wait_for() {
  local said
  for _ in {1..100}; do
    said="$(docker exec "$name" /hereabouts "$@" 2>&1)" && return
    [[ $said == *"is not an address that was added here"* ]] && return
    sleep 0.1
  done
  failed "does not answer: $said"
}
ready() { wait_for forget "$url-nobody.example.lan"; }

# refuses TEXT [OPTION OF docker run]...: the program has to stop at start with code 1 and this message.
refuses() {
  local expected="$1" said code=0
  shift
  said="$(docker run --rm --env VIRTUAL_HOST=dashboard.server-a.example.lan "$@" "$image" 2>&1)" || code=$?
  [[ $code == 1 && $said == *"$expected"* && $said == *"-v hereabouts:/data"* ]] ||
    failed "ended with $code instead of refusing the file, and said: $said"
}

logged() {
  local log
  log="$(docker logs "$name" 2>&1)"
  [[ $log == *"$1"* ]] || failed "the log does not have: $1"
}

echo "the first start draws an ID, the next ones and a new container keep it"
create ""
docker start "$name" >/dev/null
ready
read_id
first="$found_id"
docker restart "$name" >/dev/null
ready
read_id
[[ $found_id == "$first" ]] || failed "the ID changed after a restart"
docker rm --force "$name" >/dev/null
docker run --detach --name "$name" --volume "$name:/data" --env VIRTUAL_HOST=dashboard.server-a.example.lan "$image" >/dev/null
ready
read_id
[[ $found_id == "$first" ]] || failed "the ID changed with a new container"

echo "forget works, also after docker restart and after docker kill"
state="{\"version\":1,\"id\":\"$id\",\"manual\":[\"$url-b.example.lan\",\"$url-c.example.lan\",\"$url-d.example.lan\"]"
state+=",\"learned\":[{\"id\":\"91be27d04a6c4f0e8d135b79c2e4f680\",\"url\":\"$url-l.example.lan\"}]}"
create "$state"
docker start "$name" >/dev/null
ready
forget "Dashboard.Server-B.example.lan:80/" 0 "forgot $url-b.example.lan"
docker restart "$name" >/dev/null
ready
forget "$url-b.example.lan" 1 "is not an address that was added here"
forget "$url-c.example.lan" 0 "forgot $url-c.example.lan"
docker kill "$name" >/dev/null
docker start "$name" >/dev/null
ready
forget "$url-d.example.lan" 0 "forgot $url-d.example.lan"
docker restart "$name" >/dev/null
ready
read_file /data/state.json
[[ $text == *"\"id\":\"$id\",\"manual\":[],"* && $text == *"$url-l.example.lan"* ]] || failed "the file has $text"
forget "$url-p.example.lan" 1 "change PEERS"
forget "$url-l.example.lan" 1 "disappears by itself"
docker exec "$name" /hereabouts forget >/dev/null 2>&1 && failed "forget without an address does not fail"

echo "a message from another server, and debug"
other=0123456789abcdef0123456789abcdef
answer="$(curl -fsS --max-time 5 -H 'Content-Type: application/json' \
  -d "{\"protocol\":1,\"from\":\"$other\",\"servers\":[{\"id\":\"$other\",\"time\":1,\"url\":\"$url-o.example.lan\",\"future\":1}]}" \
  "http://$(docker port "$name" 8080/tcp | head -n 1)/api/v1/exchange")"
[[ $answer == "{\"protocol\":1,\"from\":\"$id\",\"servers\":["*"\"future\":1}]}" ]] || failed "answered $answer"
# The program sends by itself, and nobody is at the address in `PEERS`.
for _ in {1..150}; do
  said="$(docker exec "$name" /hereabouts debug)" || failed "debug does not work"
  [[ $said == *"$url-p.example.lan"*"from PEERS"*"unreachable: "* ]] && break
  sleep 0.1
done
[[ $said == *"$id"* && $said == *"$other"* && $said == *"$url-p.example.lan"*"from PEERS"*"unreachable: "* ]] ||
  failed "debug said: $said"
for _ in {1..50}; do
  read_file /data/state.json
  [[ $text == *"{\"id\":\"$other\",\"url\":\"$url-o.example.lan\"}"* ]] && break
  sleep 0.1
done
[[ $text == *"{\"id\":\"$other\",\"url\":\"$url-o.example.lan\"}"* ]] || failed "the address of the other server is not in the file: $text"

echo "forget and debug without a running program"
for command in "forget dash.example.lan" debug; do
  code=0
  # shellcheck disable=SC2086 # The address is a word of its own.
  said="$(docker run --rm "$image" $command 2>&1)" || code=$?
  [[ $code == 1 && $said == *"hereabouts is not running in this container" ]] || failed "ended with $code and said: $said"
done

echo "a single file that is mounted, an empty one, and one that Docker made a directory of"
printf '%s\n' "$state" >"$files/state.json"
: >"$files/empty.json"
refuses "is mounted as a single file" --volume "$files/state.json:/data/state.json"
refuses "is mounted as a single file" --volume "$files/empty.json:/data/state.json"
refuses "is mounted as a single file" --read-only --tmpfs /run --volume "$files/state.json:/data/state.json"
refuses "Docker creates one" --volume "$files/missing.json:/data/state.json"
[[ $(<"$files/state.json") == "$state" ]] || failed "the mounted file changed"

echo "a file that is not ours, and one from a newer version"
create "hunter2"
docker start "$name" >/dev/null
ready
read_file /data/state.json.corrupt
[[ $text == hunter2 ]] || failed "the old file is not kept"
read_id
logged "starts with a new ID"
create '{"version":2}'
docker start --attach "$name" >/dev/null 2>&1 && failed "started with a file of a newer version"
[[ $(docker inspect --format '{{.State.ExitCode}}' "$name") == 1 ]] || failed "did not end with 1"
logged "belongs to a newer hereabouts"
read_file /data/state.json
[[ $text == '{"version":2}' ]] || failed "the file of a newer version changed"

echo "a full disk is a warning"
docker rm --force "$name" >/dev/null
docker run --detach --name "$name" --publish 127.0.0.1::8080 --tmpfs /data:size=4k,nr_inodes=1 \
  --env VIRTUAL_HOST=dashboard.server-a.example.lan "$image" >/dev/null
wait_for healthcheck
logged "cannot write /data/state.json: No space left on device"
page="$(curl -fsS --max-time 5 "http://$(docker port "$name" 8080/tcp | head -n 1)/")"
[[ $page == *"/data/state.json could not be written"* ]] || failed "the page has no warning"

echo "a read-only container needs tmpfs: /run"
create "$state" --read-only
docker start "$name" >/dev/null
wait_for healthcheck
forget "$url-b.example.lan" 1 "hereabouts is not running in this container"
logged "needs tmpfs: /run"
create "$state" --read-only --tmpfs /run
docker start "$name" >/dev/null
ready
forget "$url-b.example.lan" 0 "forgot $url-b.example.lan"

echo "$image: keeps its file, and forget and debug work"
