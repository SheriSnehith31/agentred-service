#!/usr/bin/env bash
# Runs ON the EC2 server (installed to /opt/agentred/deploy.sh). Usage: deploy.sh <image>
set -euo pipefail
cd /opt/agentred
IMAGE="$1"
echo "IMAGE=$IMAGE" > .image.env
export IMAGE
docker compose --env-file .env --env-file .image.env pull api
docker compose --env-file .env --env-file .image.env up -d --no-build
# Wait up to 60 s for the health check, then fail loudly so the pipeline turns red.
for i in $(seq 1 30); do
  if curl -fsS http://localhost:8000/health >/dev/null; then echo "healthy: $IMAGE"; exit 0; fi
  sleep 2
done
docker compose logs --tail 50 api
exit 1
