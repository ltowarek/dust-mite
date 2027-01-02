#!/bin/bash

set -o pipefail

git ls-files -z '*.sh' | xargs -0 --no-run-if-empty shellcheck "$@"
