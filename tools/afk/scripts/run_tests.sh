#!/bin/bash

set -e

uv run --locked pytest --cov=src --cov-report=xml:coverage.xml --junitxml=results.xml -o junit_family=legacy "${@:-tests/}"
