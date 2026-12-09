#!/usr/bin/env bash
# Run from the checkout on the Ubuntu Docker host.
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
    --entrypoint /bin/bash "$image" -c '
        export PATH="/app/calibre:$PATH"
        for python in python3 /usr/bin/python3.13 /usr/local/bin/python3.13 python3.13 python3.12 python3.11; do
            if "$python" -B -c "import sqlite3, sys; sys.exit(sys.version_info < (3, 11))" >/dev/null 2>&1; then
                exec "$python" -B -m metaagent.audit --library /calibre-library "$@"
            fi
        done
        printf "%s\n" "The CWA image has no usable Python 3.11+ interpreter with SQLite support." >&2
        exit 127
    ' audit-launcher "$@"
