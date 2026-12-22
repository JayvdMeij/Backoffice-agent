#!/usr/bin/env bash
# Checks from the outside whether a version works, including its database.
# Usage: infra/check.sh https://address demo|private
set -euo pipefail

address=$1
version=$2

# The containers may be asleep, so the first answer takes a while.
curl --fail --silent --show-error --retry 20 --retry-delay 5 --retry-all-errors --max-time 60 \
  --output /dev/null "$address/api/ready"
page=$(curl --fail --silent --show-error --max-time 60 "$address/login")

login() {
  curl --silent --output /dev/null --write-out '%{http_code}' --max-time 60 \
    --request POST --header "Origin: $address" "$address/api/demo-login"
}

if [[ $version == demo ]]; then
  grep --quiet 'View demo' <<<"$page"
  [[ $(login) == 200 ]]
else
  grep --quiet 'Password' <<<"$page"
  [[ $(login) == 404 ]] # Nobody gets into the private version without a password.
fi
echo "$version works"
