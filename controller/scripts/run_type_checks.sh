#!/bin/bash

set -e

uv run --locked ty check "$@"
