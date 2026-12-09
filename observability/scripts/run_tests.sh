#!/bin/bash

set -e

# Callers pass pytest's arguments after an optional leading --.
if [[ "${1:-}" == "--" ]]; then
    shift
fi

uv run --locked pytest --junitxml=results.xml -o junit_family=legacy "${@:-tests/}"
