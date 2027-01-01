#!/bin/bash

set -e

# Requires the headless stack to be running (scripts/start_headless.sh at the repository root).
npx playwright test --project=full_stack "$@"
