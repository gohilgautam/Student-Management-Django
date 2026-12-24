#!/usr/bin/env bash
# Run on the EC2 host from a reviewed checkout. Use a unique tag per release.
set -euo pipefail
cd "$(dirname "$0")/.."
export RELEASE_TAG="$1"
[[ "$RELEASE_TAG" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}$ ]] || exit 2
[[ -s .env.prod && -s rds-ca.pem ]] || { echo "Missing environment or CA bundle"; exit 1; }
site="$(sed -n 's/^SITE_HOST=//p' .env.prod)"
[[ "$site" =~ ^[a-z0-9.-]+$ ]] || { echo "Invalid site hostname"; exit 1; }
compose=(docker compose -f compose.prod.yaml)
"${compose[@]}" config --quiet
"${compose[@]}" build --pull web
"${compose[@]}" run --rm --no-deps web python manage.py check --deploy
"${compose[@]}" run --rm --no-deps web python manage.py migrate --plan
"${compose[@]}" run --rm --no-deps web python manage.py migrate --noinput
"${compose[@]}" run --rm --no-deps web python manage.py migrate --check
"${compose[@]}" up -d --no-build --wait --wait-timeout 120 web
python3 deploy/smoke.py "https://$site"
