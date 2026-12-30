#!/usr/bin/env bash
# Publishes the images of both architectures under one name, without building anything (PLAN §5.5).
#
# usage: image/publish.sh SOURCE TARGET VERSION
#        image/publish.sh --rehearsal SOURCE VERSION
#
# SOURCE:amd64 and SOURCE:arm64 are images in this Docker. They become TARGET:VERSION. Docker has to
# be logged in to the registry of TARGET. Other tags, such as `latest`, are for `image/move-tags.sh`.
#
# A rehearsal does everything up to that and publishes nothing, so it needs no login.
#
# When TARGET:VERSION is there already with other images, nothing changes. With the same ones it stays as
# it is, so a run that broke off can be repeated.
#
# They are put together in a registry of our own, so TARGET gets no tags for a single architecture, and
# nothing at all when something is wrong with the images. The engine has to run on this machine itself, as
# on Linux: the one of Docker Desktop does not reach that registry.
set -euo pipefail

usage="usage: $0 SOURCE TARGET VERSION, or $0 --rehearsal SOURCE VERSION"
if [[ ${1:-} == --rehearsal ]]; then
  source="${2:?$usage}"
  target=""
  version="${3:?$usage}"
else
  source="${1:?$usage}"
  target="${2:?$usage}"
  version="${3:?$usage}"
fi
registry="hereabouts-registry-$$"
ours=""

finish() {
  if [[ -n $ours ]]; then docker rmi "$ours:amd64" "$ours:arm64" >/dev/null 2>&1 || true; fi
  docker rm --force --volumes "$registry" >/dev/null 2>&1 || true
}

failed() {
  echo "${target:-rehearsal}: $1" >&2
  exit 1
}

digest() {
  docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$1"
}

# The configurations of both images, which name their layers. Unlike the digest they stay the same when the
# layers are compressed again.
contents() {
  docker buildx imagetools inspect --format '{{json .Image}}' "$1"
}

for arch in amd64 arm64; do
  found="$(docker image inspect --format \
    '{{.Os}}/{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.version"}}' "$source:$arch")"
  [[ $found == "linux/$arch $version" ]] || failed "$source:$arch is $found, not linux/$arch $version"
done

trap finish EXIT
docker run --detach --name "$registry" --publish 127.0.0.1::5000 \
  registry:3@sha256:b16f50434f3fc0f545c4b340b166b0d80f229c027859729bff1407396d006586 >/dev/null
address="$(docker port "$registry" 5000/tcp | head -n 1)"
for _ in {1..30}; do
  curl -fsS --max-time 5 "http://$address/v2/" >/dev/null 2>&1 && break
  sleep 1
done
ours="$address/hereabouts"

for arch in amd64 arm64; do
  docker tag "$source:$arch" "$ours:$arch"
  docker push --quiet "$ours:$arch"
done
docker buildx imagetools create --tag "$ours:both" "$ours:amd64" "$ours:arm64"
platforms="$(docker buildx imagetools inspect \
  --format '{{range .Manifest.Manifests}}{{.Platform.OS}}/{{.Platform.Architecture}} {{end}}' "$ours:both")"
[[ $platforms == "linux/amd64 linux/arm64 " ]] || failed "the image is for $platforms"
from="$ours:both"
if [[ -z $target ]]; then
  whole="$(digest "$from")"
  echo "rehearsal: $version would be $whole"
  exit
fi
if answer="$(docker buildx imagetools inspect "$target:$version" 2>&1)"; then
  # In variables, so that the script ends when one of them cannot be read.
  published="$(contents "$target:$version")"
  tested="$(contents "$from")"
  [[ $published == "$tested" ]] ||
    failed "$version is published already, with other images. Publish its draft, or without one release the next version"
  from="$target:$version"
elif [[ $answer != *"$target:$version: not found" ]]; then
  failed "cannot see whether $version is published already: $answer"
fi
whole="$(digest "$from")"

docker buildx imagetools create --tag "$target:$version" "${from%:*}@$whole"
[[ $(digest "$target:$version") == "$whole" ]] || failed "$version is not the image that was sent, $whole"
echo "$target:$version is $whole"
