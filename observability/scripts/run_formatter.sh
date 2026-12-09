#!/bin/bash

set -e

uv run --locked ruff format "$@"
