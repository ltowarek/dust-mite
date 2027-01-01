#!/bin/bash

set -e

IMAGE_PATH="$1"
TARGET_WIDTH=1920
TARGET_HEIGHT=1440
JPEG_QUALITY=82
TMP_PATH="/tmp/$(basename "$IMAGE_PATH")"

rm -f "$TMP_PATH"

# Fill the target frame and crop from the centre, so every photo has the same final size.
convert "$IMAGE_PATH" \
    -auto-orient \
    -strip \
    -resize "${TARGET_WIDTH}x${TARGET_HEIGHT}^" \
    -gravity center \
    -background white \
    -extent "${TARGET_WIDTH}x${TARGET_HEIGHT}" \
    -sampling-factor 4:2:0 \
    -interlace Plane \
    -quality "$JPEG_QUALITY" \
    "$TMP_PATH"

mv "$TMP_PATH" "$IMAGE_PATH"
