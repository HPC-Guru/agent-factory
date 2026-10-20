#!/usr/bin/env bash
# One-time setup: create .env with generated secrets and install developer tooling.
# Safe to re-run: never overwrites an existing .env or existing secret values.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

log() { printf '[bootstrap] %s\n' "$*"; }

if [[ ! -f .env ]]; then
  cp .env.example .env
  log "Created .env from .env.example"
fi

# Fill a KEY= line only when it is empty.
fill_secret() {
  local key="$1" value
  if grep -qE "^${key}=$" .env; then
    value="$(openssl rand -hex 32)"
    sed -i.bak "s|^${key}=$|${key}=${value}|" .env && rm -f .env.bak
    log "Generated ${key}"
  fi
}

for key in POSTGRES_PASSWORD SEARXNG_SECRET SESSION_SECRET DATA_ENCRYPTION_KEY TELEGRAM_WEBHOOK_SECRET; do
  fill_secret "$key"
done

# Codespaces secrets arrive as environment variables in the dev container, not in the
# app containers. Copy any that are set into empty .env keys so compose passes them on.
for key in TELEGRAM_BOT_TOKEN ANTHROPIC_API_KEY OPENAI_COMPAT_API_KEY TAVILY_API_KEY FIRECRAWL_API_KEY VOYAGE_API_KEY LANGSMITH_API_KEY; do
  value="${!key:-}"
  if [[ -n "$value" ]] && grep -qE "^${key}=$" .env; then
    # Escape characters that are special in a sed replacement (\, &, and the | delimiter).
    escaped="${value//\\/\\\\}"
    escaped="${escaped//&/\\&}"
    escaped="${escaped//|/\\|}"
    sed -i.bak "s|^${key}=$|${key}=${escaped}|" .env && rm -f .env.bak
    log "Copied ${key} from environment into .env"
  fi
done

if ! command -v uv >/dev/null 2>&1; then
  log "Installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# uv installs into ~/.local/bin, which may not be on PATH in this shell yet.
export PATH="$HOME/.local/bin:$PATH"

if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if ! command -v pre-commit >/dev/null 2>&1; then
    uv tool install pre-commit >/dev/null 2>&1 || log "Could not install pre-commit via uv"
  fi
  if command -v pre-commit >/dev/null 2>&1; then
    pre-commit install
  else
    log "pre-commit not available; skipping hook install"
  fi
else
  log "Not a git repository yet; skipping pre-commit hook install (re-run after git init)"
fi

log "Done. Next: bash scripts/dev-up.sh"
