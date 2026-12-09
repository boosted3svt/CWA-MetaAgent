#!/usr/bin/env bash
# Run the installed CWA image by immutable ID in a disposable container.
set -euo pipefail

image_id=${1:?Usage: bash experiments/probe-calibre.sh sha256:IMAGE_ID}
if [[ ! "$image_id" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    printf '%s\n' 'Supply the local immutable image ID from docker inspect.' >&2
    exit 2
fi

docker run --rm -i --pull=never --network none --entrypoint /bin/bash "$image_id" -s <<'CONTAINER'
set -euo pipefail
# CWA's normal init adds command links for these bundled binaries.
export PATH="/app/calibre:$PATH"
export QT_QPA_PLATFORM=offscreen
for tool in calibredb ebook-meta ebook-convert; do
    if ! command -v "$tool" >/dev/null; then
        printf 'Missing %s in the disposable CWA image (checked /app/calibre and PATH).\n' "$tool" >&2
        exit 127
    fi
done
probe_dir=$(mktemp -d)
export CALIBRE_CONFIG_DIRECTORY="$probe_dir/config"
unset CALIBRE_OVERRIDE_DATABASE_PATH
cd "$probe_dir"
mkdir epub-library mobi-library mixed-library
printf '%s\n' '<html><head><title>Fixture Novel</title></head><body><h1>Fixture Novel</h1><p>Synthetic test content.</p></body></html>' > fixture.html

calibredb --version
ebook-convert fixture.html fixture.epub --title 'Fixture Novel' --authors 'Fixture Author' --series 'Fixture Series' --series-index 4.5
ebook-convert fixture.epub fixture.mobi

for format in epub mobi; do
    printf '\n--- %s before import ---\n' "$format"
    ebook-meta "fixture.$format"
    library="$probe_dir/$format-library"
    calibredb add --with-library "$library" --automerge disabled "fixture.$format"
    calibredb list --with-library "$library" --for-machine --fields title,authors,series,series_index,formats
    calibredb set_metadata --with-library "$library" --field 'series:Fixture Revised' --field 'series_index:5.5' 1
    calibredb embed_metadata --with-library "$library" --only-formats "$format" 1
    printf '\n--- %s after embedding ---\n' "$format"
    find "$library" -type f -name "*.$format" -exec ebook-meta {} \;
done

printf '\n--- new_record with same title/author and different formats ---\n'
for format in epub mobi; do
    calibredb add --with-library "$probe_dir/mixed-library" --automerge new_record "fixture.$format"
done
calibredb list --with-library "$probe_dir/mixed-library" --for-machine --fields title,authors,formats
printf '\n--- explicit series fields with two identical title/author MOBI imports ---\n'
library="$probe_dir/explicit-library"
mkdir "$library"
for index in 4.5 5.5; do
    calibredb add --with-library "$library" --automerge disabled --duplicates \
        --series 'Fixture Series' --series-index "$index" fixture.mobi
done
calibredb list --with-library "$library" --for-machine --fields title,authors,series,series_index,formats

CONTAINER
