#!/bin/bash

set -e

cd "$(dirname "${BASH_SOURCE[0]}")/.."

VENV="${XDG_CACHE_HOME:-$HOME/.cache}/dust-mite/car-agent-session-venv"
UV_PROJECT_ENVIRONMENT="$VENV" uv sync --frozen --no-dev --no-editable --reinstall-package afk --quiet --directory tools/afk

source scripts/load_env.sh .env
export GH_REPO=ltowarek/dust-mite
export GITHUB_OUTPUT=/dev/stdout
exec "$VENV/bin/python" -m afk car-agent-session "$@"
