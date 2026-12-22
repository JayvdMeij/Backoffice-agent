#!/usr/bin/env bash
# Puts the images of one commit live for one version: demo or private.
# Needs GROUP, IMAGES and COMMIT, and a signed-in Azure CLI.
set -euo pipefail

version=$1

if [[ ${ROLLBACK:-false} == true ]]; then
  # An older image does not know the newest tables, so it cannot migrate.
  echo "Going back: the database stays as it is"
else
  az containerapp job update --name "$version-migrate" --resource-group "$GROUP" \
    --image "$IMAGES-backend:$COMMIT" --output none
  execution=$(az containerapp job start --name "$version-migrate" --resource-group "$GROUP" \
    --query name --output tsv)
  for _ in $(seq 60); do
    status=$(az containerapp job execution show --name "$version-migrate" \
      --resource-group "$GROUP" --job-execution-name "$execution" \
      --query properties.status --output tsv)
    [[ $status == Running || $status == Processing || -z $status ]] || break
    sleep 10
  done
  echo "Migration: $status"
  [[ $status == Succeeded ]]
fi

for part in backend dashboard; do
  az containerapp update --name "$version-$part" --resource-group "$GROUP" \
    --image "$IMAGES-$part:$COMMIT" --output none
done
if [[ $version == private ]]; then
  az containerapp job update --name private-daily --resource-group "$GROUP" \
    --image "$IMAGES-backend:$COMMIT" --output none
fi

host=$(az containerapp show --name "$version-dashboard" --resource-group "$GROUP" \
  --query properties.configuration.ingress.fqdn --output tsv)
infra/check.sh "https://$host" "$version"
