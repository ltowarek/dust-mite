#!/bin/bash

set -o pipefail

git ls-files -z '*.yml' '*.yaml' | xargs -0 --no-run-if-empty yamllint --strict "$@"
