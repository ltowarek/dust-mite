#!/bin/bash

set -e

npx vp test run --coverage "$@"
