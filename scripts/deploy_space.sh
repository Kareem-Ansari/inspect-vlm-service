#!/usr/bin/env bash
# Upload the service to a Hugging Face Docker Space.
#   bash scripts/deploy_space.sh
# Only the files the container needs are sent: Dockerfile, requirements.txt and app/.
# The Space gets its own small README with the settings Hugging Face reads.
set -euo pipefail

SPACE="${1:-kareem-ansari/inspect-vlm-service}"
STAGE="$(mktemp -d)"

cp -R Dockerfile requirements.txt app "$STAGE"/
find "$STAGE" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$STAGE/README.md" <<'README'
---
title: Inspection VLM Service
emoji: 🔎
colorFrom: gray
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
short_description: Ask questions about inspection images
---

FastAPI service that answers questions about inspection images with SmolVLM-256M on CPU.
Open `/docs` for the interactive test page. Code: https://github.com/Kareem-Ansari/inspect-vlm-service
README

echo "Uploading to $SPACE:"
ls -A "$STAGE" "$STAGE/app"
hf upload "$SPACE" "$STAGE" . --repo-type space
rm -rf "$STAGE"
echo "Done. Build log: https://huggingface.co/spaces/$SPACE?logs=container"
