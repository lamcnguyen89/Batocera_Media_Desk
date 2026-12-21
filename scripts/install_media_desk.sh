#!/bin/bash
# Install the repository's launcher into Batocera's user services directory.
set -euo pipefail

if (( $# > 1 )) || [[ ${1-} == -* ]]; then
    printf 'Usage: %s [services-directory]\n' "${0##*/}" >&2
    exit 2
fi

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
services_dir=${1-/userdata/system/services}
launcher="$services_dir/MediaDesk"

mkdir -p -- "$services_dir"
# Stage in the destination directory so replacement is a single rename.
staged=$(mktemp -- "$services_dir/.MediaDesk.XXXXXX")
trap 'rm -f -- "$staged"' EXIT

install -m 0700 -- "$project_dir/services/MediaDesk" "$staged"
mv -fT -- "$staged" "$launcher"
printf 'Installed Media Desk service at %s\n' "$launcher"
