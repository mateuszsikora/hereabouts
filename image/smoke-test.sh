#!/usr/bin/env bash
# Starts an image, waits until Docker calls it healthy, looks for its version in the log, asks for a page
# and stops it (PLAN §5.3).
#
# usage: image/smoke-test.sh IMAGE [OPTION OF docker run]...
#
# An image of the target `old` needs `--init`. QEMU ends itself with the signal that stopped the
# program, and the first process of a container ignores that: it would hang instead of ending with 132.
set -euo pipefail

image="${1:?usage: $0 IMAGE [OPTION OF docker run]...}"
shift
container="hereabouts-smoke-$$"

finish() {
  docker logs "$container" 2>&1 | sed 's/^/  log: /' || true
  docker rm --force "$container" >/dev/null 2>&1 || true
}

failed() {
  echo "$image: $1" >&2
  exit 1
}

of_container() {
  docker inspect --format "$1" "$container"
}

trap finish EXIT
# A port of this machine that is free, and a health check that does not take 30 seconds to start.
docker run --detach --name "$container" --publish 127.0.0.1::8080 --health-interval 1s \
  --env VIRTUAL_HOST=dashboard.server-a.example.lan "$@" "$image" >/dev/null

for _ in {1..60}; do
  [[ $(of_container '{{.State.Status}}') == running ]] ||
    failed "ended by itself with exit code $(of_container '{{.State.ExitCode}}')"
  health="$(of_container '{{.State.Health.Status}}')"
  [[ $health == healthy ]] && break
  sleep 1
done
[[ $health == healthy ]] || failed "is $health after a minute: $(of_container '{{json .State.Health.Log}}')"

version="$(of_container '{{index .Config.Labels "org.opencontainers.image.version"}}')"
first="$(docker logs "$container" 2>&1 | sed -n 1p)"
[[ $first == "hereabouts $version" ]] || failed "is labelled $version, but the log begins with: $first"

address="$(docker port "$container" 8080/tcp | head -n 1)"
[[ $(curl -fsS --max-time 5 "http://$address/healthz") == ok ]] || failed "/healthz does not answer ok"
# Not `curl | grep -q`: grep ends at the first match, curl may then fail to write the rest, and with
# `pipefail` a page that is there counts as missing.
page="$(curl -fsS --max-time 5 "http://$address/")" || failed "/ does not answer"
[[ $page == *'<title>hereabouts</title>'* ]] || failed "there is no page"

SECONDS=0
docker stop -t 10 "$container" >/dev/null
took=$SECONDS
code="$(of_container '{{.State.ExitCode}}')"
[[ $code == 0 ]] || failed "stopped with exit code $code"
((took <= 5)) || failed "took $took seconds to stop"
echo "$image: healthy, answers, and stopped with exit code 0 after $took seconds"
