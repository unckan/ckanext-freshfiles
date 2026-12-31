#!/bin/bash -e
# Run lint + tests inside the isolated stack: dev/test.sh 2.11 [pytest args]
VERSION=${1:-2.11}; shift || true
PROJECT=freshfiles${VERSION//./}
docker compose -p "$PROJECT" -f "$(dirname "$0")/docker-compose.yml" exec -T ckan bash -c "
  set -e
  pip install -q -e . -r dev-requirements.txt flake8 >/dev/null 2>&1
  sed -e 's/use = config:.*/use = config:\/srv\/app\/src\/ckan\/test-core.ini/' test.ini > /tmp/test.ini
  flake8 ckanext --count --max-complexity=12 --max-line-length=130 --statistics
  ckan -c /tmp/test.ini db init >/dev/null
  pytest --ckan-ini=/tmp/test.ini --disable-warnings -p no:cacheprovider $* ckanext/freshfiles
"
