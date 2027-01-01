#!/bin/bash

set -e

uv run --locked pytest --junitxml=results.xml -o junit_family=legacy "${@:-tests/}"
