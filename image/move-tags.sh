#!/usr/bin/env bash
# Lets other tags of the image lead to a version that is published already (PLAN §5.5).
#
# usage: image/move-tags.sh TARGET VERSION TAG...
#
# Every TARGET:TAG becomes the same image as TARGET:VERSION, for both architectures. Docker has to be logged
# in to the registry of TARGET. It can be repeated. Which tags a version gets is up to `scripts/release.py`.
set -euo pipefail

usage="usage: $0 TARGET VERSION TAG..."
target="${1:?$usage}"
version="${2:?$usage}"
: "${3:?$usage}"
shift 2

digest() {
  docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$1"
}

whole="$(digest "$target:$version")"
for tag in "$@"; do
  docker buildx imagetools create --tag "$target:$tag" "$target@$whole"
  [[ $(digest "$target:$tag") == "$whole" ]] || {
    echo "$target: $tag is not the image of $version, $whole" >&2
    exit 1
  }
  echo "$target:$tag is $whole"
done
