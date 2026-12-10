#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# The afk package and its locked runtime dependencies, outside the repository.
export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/dust-mite/car-agent-session-venv"
uv sync --frozen --no-dev --no-editable --quiet --directory tools/afk

source scripts/load_env.sh
export GH_REPO=ltowarek/dust-mite
exec "$UV_PROJECT_ENVIRONMENT/bin/python" scripts/run_car_agent_session.py "$@"
