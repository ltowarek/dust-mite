#!/bin/bash

set -e

uv run --locked mypy "$@"
