#!/usr/bin/env bash
# Run from the extracted bundle on the Ubuntu Docker host.
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
container=${CWA_CONTAINER:-calibre-web-automated}
image=$(docker inspect --format '{{.Image}}' "$container")
library=${CWA_LIBRARY:-$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/calibre-library"}}{{.Source}}{{end}}{{end}}' "$container")}
if [[ -z "$library" || ! -r "$library/metadata.db" ]]; then
    printf '%s\n' 'metadata.db was not found. Set CWA_LIBRARY to the host path of a readable Calibre library or snapshot.' >&2
    exit 2
fi
docker run --rm --pull=never --network none --read-only \
    --tmpfs /tmp:rw,nosuid,nodev,size=512m \
    --mount "type=bind,src=$library,dst=/calibre-library,readonly" \
    --mount "type=bind,src=$project/metaagent,dst=/probe/metaagent,readonly" \
    --workdir /probe --env HOME=/tmp --env XDG_CACHE_HOME=/tmp/cache \
    --env PATH=/app/calibre:/usr/bin:/bin \
    --entrypoint /usr/bin/python3 "$image" \
    -B -m metaagent.audit --library /calibre-library "$@"
