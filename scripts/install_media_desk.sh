#!/bin/bash
# Set up Media Desk configuration and install its Batocera service launcher.
set -euo pipefail

if (( $# > 1 )) || [[ ${1-} == -* ]]; then
    printf 'Usage: %s [services-directory]\n' "${0##*/}" >&2
    exit 2
fi

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
services_dir=${1-/userdata/system/services}
launcher="$services_dir/MediaDesk"
env_file="$project_dir/.env"

if [[ ! -e "$env_file" && ! -L "$env_file" ]]; then
    (
        staged_env=$(mktemp -- "$project_dir/.env.XXXXXX")
        trap 'rm -f -- "$staged_env"' EXIT
        install -m 0600 -- "$project_dir/.env.example" "$staged_env"
        # Publish the complete file without replacing one created by another install.
        mv -nT -- "$staged_env" "$env_file"
        if [[ ! -e "$staged_env" ]]; then
            printf 'Created Media Desk configuration at %s\n' "$env_file"
        fi
    )
fi

mkdir -p -- "$services_dir"
# Stage in the destination directory so replacement is a single rename.
staged=$(mktemp -- "$services_dir/.MediaDesk.XXXXXX")
trap 'rm -f -- "$staged"' EXIT

install -m 0700 -- "$project_dir/services/MediaDesk" "$staged"
mv -fT -- "$staged" "$launcher"
printf 'Installed Media Desk service at %s\n' "$launcher"

# Use the app's settings parser and read the URL from .env.
if public_url=$(cd -- "$project_dir" && env -u MEDIA_DESK_PUBLIC_URL /usr/bin/python3 -B -c \
    'from media_engine.settings import public_url; print(public_url())' 2>/dev/null) && [[ -n "$public_url" ]]; then
    printf 'After starting Media Desk, open %s\n' "$public_url"
else
    printf 'Check MEDIA_DESK_PUBLIC_URL in %s for the web interface address.\n' "$env_file"
fi
printf 'If prompted to sign in, use the password set in MEDIA_DESK_PASSWORD in %s\n' "$env_file"
