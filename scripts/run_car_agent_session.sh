#!/bin/bash

set -e

cd "$(dirname "${BASH_SOURCE[0]}")/.."

export AFK_PR="$1"
export AFK_DRY_RUN=false
if [ "$2" = "--dry-run" ]; then
    AFK_DRY_RUN=true
fi

export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/dust-mite/car-agent-session-venv"
uv sync --frozen --no-dev --no-editable --quiet --directory tools/afk

source scripts/load_env.sh
export GH_REPO=ltowarek/dust-mite
export GITHUB_OUTPUT=/dev/stdout
exec "$UV_PROJECT_ENVIRONMENT/bin/python" -m afk car-session
