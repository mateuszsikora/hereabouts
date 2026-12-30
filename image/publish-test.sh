#!/usr/bin/env bash
# Tests `image/publish.sh` and `image/move-tags.sh` with two tiny images and a registry of its own in place of
# ghcr.io (PLAN §5.5).
#
# usage: image/publish-test.sh
#
# Like the first one it needs an engine on this machine itself, not the one of Docker Desktop.
set -euo pipefail

name="hereabouts-publish-$$"
files="$(mktemp -d)"
target=""

finish() {
  docker rm --force --volumes "$name" >/dev/null 2>&1 || true
  for image in "$name" "$name-other" "$name-swapped" "$name-twice"; do
    docker rmi "$image:amd64" "$image:arm64" >/dev/null 2>&1 || true
  done
  rm -rf "$files"
}
trap finish EXIT

failed() {
  echo "publish-test: $1" >&2
  exit 1
}

raw() {
  docker buildx imagetools inspect --raw "$target$1"
}

# refused TEXT COMMAND...: the command has to fail and to say this.
refused() {
  local text="$1" said
  shift
  if said="$("$@" 2>&1)"; then failed "accepted: $*"; fi
  [[ $said == *"$text"* ]] || failed "$* should have said \"$text\", but said: $said"
}

tags() {
  curl -fsS --max-time 5 "http://${target%%/*}/v2/${target#*/}/tags/list"
}

cat >"$files/Dockerfile" <<'END'
FROM scratch
ARG TARGETARCH
COPY Dockerfile /$TARGETARCH
LABEL org.opencontainers.image.version="1.2.3"
END
# build NAME: the images of both architectures.
build() {
  for arch in amd64 arm64; do
    docker buildx build --quiet --provenance=false --platform "linux/$arch" --tag "$1:$arch" --load "$files" >/dev/null
  done
}

build "$name"
# The same version, but another program.
echo "# changed" >>"$files/Dockerfile"
build "$name-other"
# Only one of the two images is wrong: here the one for amd64, there the one for arm64.
docker tag "$name:arm64" "$name-swapped:amd64"
docker tag "$name:arm64" "$name-swapped:arm64"
docker tag "$name:amd64" "$name-twice:amd64"
docker tag "$name:amd64" "$name-twice:arm64"

registry="$(sed -n 's/^  \(registry:3@sha256:[0-9a-f]*\).*/\1/p' image/publish.sh)"
docker run --detach --name "$name" --publish 127.0.0.1::5000 "$registry" >/dev/null
target="$(docker port "$name" 5000/tcp | head -n 1)/someone/hereabouts"
for _ in {1..30}; do
  curl -fsS --max-time 5 "http://${target%%/*}/v2/" >/dev/null 2>&1 && break
  sleep 1
done

refused "is linux/amd64 1.2.3, not linux/amd64 1.2.4" image/publish.sh "$name" "$target" 1.2.4
refused "is linux/arm64 1.2.3, not linux/amd64 1.2.3" image/publish.sh "$name-swapped" "$target" 1.2.3
refused "is linux/amd64 1.2.3, not linux/arm64 1.2.3" image/publish.sh "$name-twice" "$target" 1.2.3
refused "is linux/amd64 1.2.3, not linux/arm64 1.2.3" image/publish.sh --rehearsal "$name-twice" 1.2.3
# Nobody listens there. That is not the same as a version that is not published.
refused "cannot see whether 1.2.3 is published already" image/publish.sh "$name" 127.0.0.1:9/someone/hereabouts 1.2.3
refused "$target:1.2.3: not found" image/move-tags.sh "$target" 1.2.3 latest
said="$(image/publish.sh --rehearsal "$name" 1.2.3)"
[[ $said == *"rehearsal: 1.2.3 would be sha256:"* ]] || failed "the rehearsal said: $said"
if tags >/dev/null 2>&1; then failed "something was published by a rehearsal or although the images are wrong"; fi

image/publish.sh "$name" "$target" 1.2.3
whole="$(raw :1.2.3)"
refused "1.2.3 is published already, with other images" image/publish.sh "$name-other" "$target" 1.2.3
found="$(tags)"
[[ $found == *'"tags":["1.2.3"]'* && $(raw :1.2.3) == "$whole" ]] || failed "a refused image changed something: $found"

# As if the first run broke off after publishing.
image/publish.sh "$name" "$target" 1.2.3
found="$(tags)"
[[ $found == *'"tags":["1.2.3"]'* && $(raw :1.2.3) == "$whole" ]] || failed "repeating it changed something: $found"

# `latest` leads to another image until it is moved.
docker tag "$name-other:amd64" "$target:latest"
docker push --quiet "$target:latest"
docker rmi "$target:latest" >/dev/null
# As if the first run broke off between the two tags.
image/move-tags.sh "$target" 1.2.3 1.2
image/move-tags.sh "$target" 1.2.3 1.2 latest
found="$(tags)"
[[ $found == *'"tags":["1.2","1.2.3","latest"]'* ]] || failed "the tags are $found"
[[ $(raw :1.2.3) == "$whole" ]] || failed "moving the other tags changed the published image"
[[ $(raw :1.2) == "$whole" && $(raw :latest) == "$whole" ]] || failed "the tags lead to different images"

# What arrives has the layers of the images that were given.
for arch in amd64 arm64; do
  digest="$(docker buildx imagetools inspect --format \
    "{{range .Manifest.Manifests}}{{if eq .Platform.Architecture \"$arch\"}}{{.Digest}}{{end}}{{end}}" "$target:1.2.3")"
  docker pull --quiet --platform "linux/$arch" "$target@$digest" >/dev/null
  layers="$(docker image inspect --format '{{.Architecture}} {{json .RootFS.Layers}}' "$target@$digest")"
  docker rmi "$target@$digest" >/dev/null
  [[ $layers == "$(docker image inspect --format '{{.Architecture}} {{json .RootFS.Layers}}' "$name:$arch")" ]] ||
    failed "the image for $arch is another one: $layers"
done

left="$(docker ps --all --quiet --filter "name=hereabouts-registry-"; docker images --format '{{.Repository}}' |
  grep '^127\.0\.0\.1:[0-9]*/hereabouts$' || true)"
[[ -z $left ]] || failed "the script left something behind: $left"
echo "publish-test: both images arrived, and all three tags lead to them"
