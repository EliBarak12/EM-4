#!/bin/sh
set -eu
cd "$(dirname "$0")"
(cd dashboard && npm ci && npm run build)
uv build --wheel -o launcher
(cd launcher && npm pack)
