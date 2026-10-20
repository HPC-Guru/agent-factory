#!/usr/bin/env bash
# Start the local infrastructure (postgres, redis, ollama, searxng), wait for health,
# pull the Ollama models for this environment, and verify SearXNG's JSON API.
# Adds the `app` profile automatically once backend/ and frontend/ Dockerfiles exist.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

log() { printf '[dev-up] %s\n' "$*"; }
die() { printf '[dev-up] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -f .env ]] || die ".env missing — run: bash scripts/bootstrap.sh"
command -v docker >/dev/null 2>&1 || die "docker not found"

set -a
# shellcheck source=/dev/null
source .env
set +a

app_env="${APP_ENV:-}"
if [[ -z "$app_env" ]]; then
  if [[ "${CODESPACES:-}" == "true" ]]; then app_env="codespaces"; else app_env="local"; fi
fi
log "Environment: ${app_env}"

profiles=(--profile local)
if [[ -f backend/Dockerfile && -f frontend/Dockerfile ]]; then
  profiles+=(--profile app)
  log "App Dockerfiles found — starting api, worker, web too"
fi

docker compose "${profiles[@]}" up -d

wait_healthy() {
  local service="$1" timeout="${2:-120}" waited=0 cid status
  cid="$(docker compose ps -q "$service")"
  [[ -n "$cid" ]] || die "service ${service} has no container"
  while true; do
    status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid")"
    [[ "$status" == "healthy" || "$status" == "running" ]] && { log "${service}: ${status}"; return 0; }
    (( waited >= timeout )) && die "${service} not healthy after ${timeout}s (status: ${status})"
    sleep 3; waited=$((waited + 3))
  done
}

wait_healthy postgres
wait_healthy redis
wait_healthy ollama 180

if [[ "$app_env" == "codespaces" ]]; then
  chat_model="${OLLAMA_MODEL_CODESPACES:-llama3.2:3b}"
else
  chat_model="${OLLAMA_MODEL:-llama3.1:8b}"
fi
embed_model="${OLLAMA_EMBED_MODEL:-nomic-embed-text}"

# Pull only what the configured providers use: a hosted LLM needs no local chat model.
models=()
[[ "${LLM_PROVIDER:-ollama}" == "ollama" ]] && models+=("$chat_model")
[[ "${EMBEDDING_PROVIDER:-ollama}" == "ollama" ]] && models+=("$embed_model")
for model in "${models[@]}"; do
  log "Ensuring Ollama model: ${model}"
  docker compose exec -T ollama ollama pull "$model"
done

# SearXNG has no healthcheck in compose; poll the JSON endpoint directly.
log "Checking SearXNG JSON API"
for _ in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' 'http://127.0.0.1:8080/search?q=test&format=json' || true)"
  case "$code" in
    200) log "SearXNG JSON API: OK"; break ;;
    403) die "SearXNG returned 403 — JSON format not enabled; check infra/searxng/settings.yml is mounted" ;;
    *)   sleep 2 ;;
  esac
done
[[ "${code:-}" == "200" ]] || die "SearXNG not answering (last HTTP code: ${code:-none})"

if [[ " ${profiles[*]} " == *" app "* ]]; then
  wait_healthy api 240
  wait_healthy web 120
  log "Console ready: http://localhost:3000 (first visit creates the owner account)"
else
  log "Infrastructure ready."
fi
