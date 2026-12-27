#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Build the same scene and map dependencies as the existing Docker service.
map_dir="$(mktemp -d)"
trap 'rm -rf "$map_dir"' EXIT
npm ci --prefix frontend --no-audit --no-fund
(
  cd frontend
  npx --no-install vite build --config vite.v2.config.ts
)
npm install --prefix "$map_dir" --ignore-scripts --no-audit --no-fund --save-exact leaflet@1.9.4 protomaps-leaflet@5.1.0
mkdir -p backend/v2_web/vendor
cp "$map_dir/node_modules/leaflet/dist/leaflet.js" \
   "$map_dir/node_modules/leaflet/dist/leaflet.css" \
   "$map_dir/node_modules/protomaps-leaflet/dist/protomaps-leaflet.js" \
   backend/v2_web/vendor/
cp frontend/dist-v2-scene/scene.js backend/v2_web/scene.js
cp frontend/public/assets/oil-terminal.webp backend/v2_web/oil-terminal.webp

# Fail the build rather than deploy a page with missing map/3D assets.
for file in home.html index.html dashboard.html workspace-preview.webp scene.js oil-terminal.webp vendor/leaflet.js vendor/leaflet.css vendor/protomaps-leaflet.js; do
  test -s "backend/v2_web/$file"
done
