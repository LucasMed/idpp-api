#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/test-postgres.sh [pytest arguments...]

Run pytest against a temporary PostgreSQL 17 test database. The database is
isolated from the development Compose project and removed when pytest exits.

Examples:
  scripts/test-postgres.sh
  scripts/test-postgres.sh apps/api/tests/test_auth_rbac_edges.py -k csrf

Requirements:
  - A local Docker Engine and Docker Compose plugin
  - The postgres:17-alpine image already present locally
  - Project dependencies installed in .venv
EOF
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  usage
  exit 0
fi

die() {
  printf 'test-postgres: %s\n' "$*" >&2
  exit 1
}

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
compose_file="$repo_root/compose.test.yaml"
python="$repo_root/.venv/bin/python"
image="postgres:17-alpine"

command -v docker >/dev/null 2>&1 || die "Docker is required."
docker compose version >/dev/null 2>&1 || die "The Docker Compose plugin is required."

docker_context="${DOCKER_CONTEXT:-}"
if [[ -z "$docker_context" ]]; then
  docker_context="$(docker context show)" || die "Could not determine the Docker context."
fi
docker_endpoint="$(
  docker context inspect "$docker_context" --format '{{.Endpoints.docker.Host}}'
)" || die "Could not inspect the Docker context."
[[ "$docker_endpoint" == unix://* ]] ||
  die "Refusing a non-local Docker context; select a local Unix-socket context."
if [[ -n "${DOCKER_HOST:-}" && "$DOCKER_HOST" != unix://* ]]; then
  die "Refusing a non-local DOCKER_HOST."
fi

docker image inspect "$image" >/dev/null 2>&1 ||
  die "Local image $image is missing. Pull it explicitly before running this script."
[[ -x "$python" ]] || die "Project environment is missing; install dependencies in .venv first."
"$python" -m pytest --version >/dev/null 2>&1 ||
  die "pytest is not installed in .venv; install project development dependencies first."

project_name="idpp-test-$(date +%s)-$$"
compose=(docker compose --project-name "$project_name" --file "$compose_file")
run_compose() {
  IDPP_TEST_DB_PORT=0 "${compose[@]}" "$@"
}

compose_started=false
cleanup() {
  local exit_code=$?
  trap - EXIT
  if [[ "$compose_started" == true ]]; then
    if ! run_compose down --volumes --remove-orphans >/dev/null; then
      printf 'test-postgres: warning: could not fully remove the temporary Compose project\n' >&2
      [[ "$exit_code" -ne 0 ]] || exit_code=1
    fi
  fi
  exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

compose_started=true
run_compose up --pull never --detach --wait

port_binding="$(run_compose port db 5432)" ||
  die "Could not determine the temporary PostgreSQL port."
host_port="${port_binding##*:}"
[[ "$host_port" =~ ^[0-9]+$ ]] ||
  die "Docker returned an invalid PostgreSQL port binding."

test_database_url="postgresql+psycopg://idpp_test:idpp-test-only@127.0.0.1:${host_port}/idpp_test"
printf 'Running pytest with a temporary PostgreSQL database on 127.0.0.1:%s.\n' "$host_port"
TEST_DATABASE_URL="$test_database_url" "$python" -m pytest \
  -c "$repo_root/apps/api/pyproject.toml" "$@"
