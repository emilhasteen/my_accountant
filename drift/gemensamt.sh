# Read by the scripts beside it. Settings come from .env, or from the environment.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")"

setting() {
    # The value of one setting. The file is not run as code.
    local value=${!1:-}
    [ -n "$value" ] || value=$(sed -n "s/^$1=//p" .env | tail -n 1)
    printf '%s' "$value"
}

signal() {
    # Tell the monitoring service that all is well. It raises the alarm when this stops.
    local address
    address=$(setting "$1")
    [ -z "$address" ] || curl -fsS --max-time 20 --retry 3 -o /dev/null "$address"
}

sql() {
    docker compose exec -T db psql -v ON_ERROR_STOP=1 -qAt -U postgres -d bok "$@"
}
