#!/bin/bash

set -e

SCRIPTPATH=$(dirname "$0")

"$SCRIPTPATH/run_vitest.sh"
"$SCRIPTPATH/run_e2e_tests.sh"
