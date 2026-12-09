#!/bin/bash

set -e

uv lock --upgrade-package "$1"
