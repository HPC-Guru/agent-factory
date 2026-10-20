#!/usr/bin/env bash
# Copy Terraform's `github_variables` output into GitHub repository variables, which the deploy
# workflow uses to render infra/ecs/*.json. Requires: terraform (initialised here), gh (logged in), jq.
#   bash infra/terraform/sync-github-vars.sh [owner/repo]
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
repo_args=()
[[ $# -ge 1 ]] && repo_args=(--repo "$1")

for tool in terraform gh jq; do
  command -v "$tool" >/dev/null 2>&1 || { echo "missing: $tool" >&2; exit 1; }
done

terraform output -json github_variables | jq -r 'to_entries[] | "\(.key)\t\(.value)"' |
  while IFS=$'\t' read -r name value; do
    gh variable set "$name" --body "$value" "${repo_args[@]}"
    echo "set ${name}"
  done
