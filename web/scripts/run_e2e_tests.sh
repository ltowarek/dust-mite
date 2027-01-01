#!/bin/bash

set -e

npx playwright test --project=firefox "$@"
