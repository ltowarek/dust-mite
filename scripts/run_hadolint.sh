#!/bin/bash

set -o pipefail

git ls-files -z 'Dockerfile' '*/Dockerfile' | xargs -0 --no-run-if-empty hadolint "$@"
