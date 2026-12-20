#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
DIR=/opt/Open-X-Panel
[[ -d "$DIR" ]] || { echo "Panel directory not found."; exit 0; }
echo "This stops panel containers and removes its Nginx site."
echo "Database volume, .env, TLS certificates and BackPack are preserved by default."
read -r -p "Type REMOVE-OPENX to continue: " CONFIRM
[[ "$CONFIRM" == REMOVE-OPENX ]] || { echo "Cancelled."; exit 0; }
cd "$DIR"
docker compose down --remove-orphans || true
rm -f /etc/nginx/sites-enabled/openx-panel /etc/nginx/sites-available/openx-panel
nginx -t && systemctl reload nginx || true
read -r -p "Also archive then delete source and .env? (yes/NO): " PURGE
if [[ "$PURGE" == yes ]]; then
  tar -czf "/root/openx-panel-files-$(date +%Y%m%d-%H%M%S).tar.gz" -C /opt Open-X-Panel
  rm -rf "$DIR"
fi
read -r -p "Permanently delete OpenX database volume? (yes/NO): " DROP
if [[ "$DROP" == yes ]]; then
  docker volume ls --format '{{.Name}}' | grep -E '(^|_)openx-data$' | while read -r v; do docker volume rm "$v"; done
fi
echo "Panel removal finished. BackPack and unrelated services were not touched."
