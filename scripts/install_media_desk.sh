#!/bin/bash
# Set up Media Desk, its Batocera service and Labwc's headless display fallback.
set -euo pipefail

if (( $# > 1 )) || [[ ${1-} == -* ]]; then
    printf 'Usage: %s [services-directory]\n' "${0##*/}" >&2
    exit 2
fi

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
batocera_system_dir=/userdata/system
services_dir=${1-$batocera_system_dir/services}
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

# Only configure the live compositor when installing into Batocera's service directory.
if [[ $services_dir -ef $batocera_system_dir/services && -x /usr/bin/labwc-launch ]]; then
    (
        labwc_config="$batocera_system_dir/.config/labwc"
        fallback="$labwc_config/environment.d/50-media-desk.env"
        [[ ! -e "$fallback" && ! -L "$fallback" ]] || exit 0

        # Keep any fallback setting the user already supplied to Labwc.
        for config_file in "$labwc_config/environment" "$labwc_config"/environment.d/*.env; do
            if [[ -f "$config_file" ]] && grep -Eq '^[[:space:]]*LABWC_FALLBACK_OUTPUT[[:space:]]*=' "$config_file"; then
                printf 'Using the existing Labwc fallback setting in %s\n' "$config_file"
                exit 0
            fi
        done

        mkdir -p -- "$labwc_config/environment.d"
        staged_fallback=$(mktemp -- "$fallback.XXXXXX")
        trap 'rm -f -- "$staged_fallback"' EXIT
        printf 'LABWC_FALLBACK_OUTPUT=NOOP-MediaDesk\n' > "$staged_fallback"
        mv -nT -- "$staged_fallback" "$fallback"
        [[ ! -e "$staged_fallback" ]] || exit 0
        printf 'Installed Kodi virtual display fallback at %s\n' "$fallback"
        if labwc_pid=$(pgrep -o -x labwc) && ! LABWC_PID="$labwc_pid" labwc --reconfigure; then
            printf 'Labwc reload failed. The virtual display setting will load the next time Labwc starts.\n' >&2
        fi
    )
fi

# Use the app's settings parser and read the URL from .env.
if public_url=$(cd -- "$project_dir" && env -u MEDIA_DESK_PUBLIC_URL /usr/bin/python3 -B -c \
    'from media_engine.settings import public_url; print(public_url())' 2>/dev/null) && [[ -n "$public_url" ]]; then
    printf 'After starting Media Desk, open %s\n' "$public_url"
else
    printf 'Check MEDIA_DESK_PUBLIC_URL in %s for the web interface address.\n' "$env_file"
fi
printf 'If prompted to sign in, use the password set in MEDIA_DESK_PASSWORD in %s\n' "$env_file"
