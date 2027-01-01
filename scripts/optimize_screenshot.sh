#!/bin/bash

set -e

IMAGE_PATH="$1"
TARGET_WIDTH=1920
TARGET_HEIGHT=1440
TMP_PATH="/tmp/$(basename "$IMAGE_PATH")"

rm -f "$TMP_PATH"

convert "$IMAGE_PATH" \
    -auto-orient \
    -strip \
    -resize "${TARGET_WIDTH}x${TARGET_HEIGHT}>" \
    -define png:compression-level=9 \
    -define png:compression-strategy=1 \
    "$TMP_PATH"

mv "$TMP_PATH" "$IMAGE_PATH"
