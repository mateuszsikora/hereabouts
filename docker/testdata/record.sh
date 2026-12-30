#!/usr/bin/env bash
# Records the answers of the newest Docker Engine into this directory, and its version with the date into README.md.
# The engine runs in a container of its own, so nothing of this machine gets into the answers.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
engine=hereabouts-fixture-engine

inside() { docker exec -i "$engine" "$@"; }
answer() { inside wget -qO- "http://127.0.0.1:2375$1" | python3 -m json.tool; }

# No --rm: a name that is taken already is an error here, and the trap must not remove that container.
docker pull --quiet docker:dind
docker run --detach --privileged --name "$engine" docker:dind \
    dockerd --host=unix:///var/run/docker.sock --host=tcp://127.0.0.1:2375 --tls=false >/dev/null
trap 'docker rm --force --volumes "$engine" >/dev/null' EXIT

for _ in $(seq 60); do
    if inside docker version >/dev/null 2>&1; then break; fi
    sleep 1
done
engine_version="$(inside docker version --format '{{.Server.Version}} (API {{.Server.APIVersion}})')"

inside docker compose --file - up --detach --wait <compose.yaml
# Without Compose, and stopped.
inside docker run --name wiki --hostname wiki --network none \
    --env VIRTUAL_HOST=wiki.example.lan --env CERT_NAME=example.lan busybox:stable true

answer '/containers/json?all=1' >containers.json
for name in photos-gallery-1 photos-database-1 wiki; do
    answer "/containers/$name/json" >"inspect-$name.json"
done

python3 - "Docker Engine $engine_version answered on $(date -u +%Y-%m-%d)" <<'END'
import re
import sys
from pathlib import Path

readme = Path("README.md")
text, count = re.subn(r"Docker Engine \S+ \(API \S+\) answered on [0-9-]+", lambda _: sys.argv[1],
                      readme.read_text(encoding="utf-8"))
if count != 1:
    sys.exit("README.md has to say once which engine answered and when")
readme.write_text(text, encoding="utf-8")
print(sys.argv[1])
END
