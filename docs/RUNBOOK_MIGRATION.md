# Migration Runbook — local → Codespaces → AWS

Status: current for M7. Infrastructure is `infra/terraform/`; task definitions are `infra/ecs/*.json`
(used by both Terraform and `.github/workflows/deploy.yml`). Keep this file in step with them.

## 1. Local → GitHub

1. Create an empty private repository on GitHub.
2. Push:

   ```bash
   git init && git add -A && git commit -m "feat: agent factory M0–M7"
   git branch -M main
   git remote add origin git@github.com:<you>/agent-factory.git
   git push -u origin main
   ```

3. Settings → Code security: enable **secret scanning** and **push protection**.
4. CI runs every job on the first push: repo hygiene, backend, frontend, infra, and the Playwright
   E2E stack. All must be green before deploying.
5. Optional, to measure the verifier eval in CI against a real model: repository variables
   `EVAL_LLM_PROVIDER`, `EVAL_MODEL` (and `EVAL_OPENAI_COMPAT_BASE_URL`), secrets
   `EVAL_ANTHROPIC_API_KEY` or `EVAL_OPENAI_COMPAT_API_KEY`, and `EVAL_REQUIRE_PROVIDER=true`.
   Without them the eval harness runs and reports "skipped".

## 2. GitHub → Codespaces

1. Codespaces secrets (Settings → Secrets and variables → Codespaces): `TELEGRAM_BOT_TOKEN` and, for
   hosted models/search, any of `ANTHROPIC_API_KEY`, `OPENAI_COMPAT_API_KEY`, `TAVILY_API_KEY`,
   `FIRECRAWL_API_KEY`, `VOYAGE_API_KEY`. `bootstrap.sh` copies them into empty `.env` keys. Added a
   secret later? Re-run `bash scripts/bootstrap.sh`.
2. Create the codespace (8-core or larger). `bootstrap.sh` and `dev-up.sh` run automatically; port
   3000 opens the console.
3. CPU-only codespaces run `OLLAMA_MODEL_CODESPACES`; for speed set `LLM_PROVIDER=openai_compatible`
   (or `anthropic`) in `.env` and `dev-up.sh` skips the local chat model.
4. Telegram runs in **polling** mode; the app deletes any registered webhook on startup.

## 3. Codespaces → AWS

### 3.1 Prerequisites

- AWS account, an admin-capable profile for the one-time Terraform apply, Terraform ≥ 1.9 (CI pins
  1.16.6), `gh`, `jq`, Docker.
- A hostname (e.g. `agents.example.com`). With a Route 53 hosted zone, Terraform creates the alias
  record and a DNS-validated ACM certificate; otherwise supply `certificate_arn` and point DNS at the
  `alb_dns_name` output.
- An S3 bucket for Terraform state (versioning and encryption on).

### 3.2 Provision

```bash
cd infra/terraform
cp backend.hcl.example backend.hcl            # bucket, key, region
cp terraform.tfvars.example terraform.tfvars  # domain, zone, repo, models
terraform init -backend-config=backend.hcl
terraform test                                 # offline check with mocked providers
terraform plan                                 # review every resource
```

First apply in two steps, because the services need images that do not exist yet:

```bash
terraform apply -target='aws_ecr_repository.app'      # ECR first
# Push bootstrap images (the tag the first task definitions reference):
REGISTRY=$(aws sts get-caller-identity --query Account --output text).dkr.ecr.<region>.amazonaws.com
aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
docker build --target runtime -t "$REGISTRY/agent-factory-backend:bootstrap" ../../backend && docker push "$REGISTRY/agent-factory-backend:bootstrap"
docker build --target runtime -t "$REGISTRY/agent-factory-frontend:bootstrap" ../../frontend && docker push "$REGISTRY/agent-factory-frontend:bootstrap"
terraform apply                                # everything else
```

Creates: VPC (2 AZs, private subnets behind NAT), ECR, ECS Fargate cluster with `api`, `worker`,
`web` services (Service Connect, circuit-breaker rollback, CPU/memory autoscaling), RDS Postgres 16
(encrypted, TLS-only; the first migration enables pgvector), ElastiCache (Valkey, TLS + auth), ALB
(HTTP→HTTPS, TLS 1.2/1.3; `/telegram/webhook` routed to the API, everything else to the console),
Secrets Manager, CloudWatch logs and alarms (SNS → `alarm_email`), and the GitHub OIDC deploy role.

### 3.3 Secrets

- `agent-factory/production/infra` — managed by Terraform: `DATABASE_URL`, `REDIS_URL`,
  `SESSION_SECRET`, `DATA_ENCRYPTION_KEY`, `TELEGRAM_WEBHOOK_SECRET`.
- `agent-factory/production/providers` — created with empty values; fill it yourself (Terraform
  ignores later changes, so keys never live in Terraform state):

  ```bash
  aws secretsmanager put-secret-value --secret-id agent-factory/production/providers --secret-string '{
    "ANTHROPIC_API_KEY":"…","OPENAI_COMPAT_API_KEY":"","VOYAGE_API_KEY":"…","TAVILY_API_KEY":"…",
    "FIRECRAWL_API_KEY":"…","TELEGRAM_BOT_TOKEN":"…","LANGSMITH_API_KEY":""}'
  ```

  Keep every key present (empty string = not configured); ECS refuses to start a task if a referenced
  key is missing. Keys can also be stored later from the console's Settings screen (encrypted in
  Postgres, they take precedence over these).
- Restart tasks to pick up new values: `aws ecs update-service --cluster agent-factory-production --service agent-factory-api --force-new-deployment` (repeat for worker).

### 3.4 GitHub configuration

1. `bash infra/terraform/sync-github-vars.sh <you>/agent-factory` copies the `github_variables`
   output into repository variables (role ARN, cluster, ECR repos, secret ARNs, log group, URLs,
   model settings). Nothing secret is stored in GitHub.
2. Settings → Environments → **`production`**: add required reviewers. This is the manual approval
   gate; the AWS deploy role trusts only this environment.

### 3.5 Deploy

Merging to `main` runs CI; on success `deploy.yml` waits for approval, builds and pushes images
tagged with the commit SHA (ECR tags are immutable), renders `infra/ecs/*.json`, and rolls out
`api` (migrations run on start under an advisory lock) → `worker` → `web`, waiting for stability
at each step, then smoke-tests `/healthz` and `/login`. A failing deployment rolls back
automatically (ECS circuit breaker). Manual run: Actions → *Deploy to AWS* → *Run workflow*.

Rollback to a previous build: re-run the deploy workflow for that commit, or
`aws ecs update-service --service agent-factory-api --task-definition agent-factory-api:<revision>`.

### 3.6 Data migration (optional)

Only if local agents should carry over:

```bash
docker compose exec -T postgres pg_dump -U agentfactory -Fc agentfactory > agentfactory.dump
pg_restore --no-owner -d "$RDS_URL" agentfactory.dump   # from a host inside the VPC (e.g. ECS Exec)
```

Simpler and safer: export each agent's bundle from the console and import it in production.

### 3.7 Telegram cutover (in this order)

1. Stop every polling instance (local and Codespaces) for this bot.
2. Put `TELEGRAM_BOT_TOKEN` in the providers secret and force a new API deployment. On AWS the
   mode is `webhook`, the URL is `https://<domain>/telegram/webhook`, and the secret token comes
   from the infra secret.
3. The API registers the webhook on startup. Check `getWebhookInfo` (URL set, no recent errors).
4. Link the chat from Settings → Telegram, then send `/status`.

Rollback: set `TELEGRAM_MODE=polling` on a local instance; it deletes the webhook on startup.

### 3.8 Go-live checks

- [ ] `https://<domain>/healthz` and `/login` return 200; the `api` target group is healthy
- [ ] Create a test agent end to end; the Ready moment appears; export downloads a zip
- [ ] A chat answer shows a verification badge with sources
- [ ] `/study <topic>` from Telegram completes and publishes a new persona version
- [ ] CloudWatch Logs (`/ecs/agent-factory-production`) show JSON logs with `run_id`
- [ ] A deliberately low task budget in Guardrails stops a run cleanly with a report
- [ ] Alarm emails confirmed (SNS subscription)

### 3.9 Costs to know

NAT gateway, ALB, RDS and ElastiCache bill hourly even when idle. `single_nat_gateway = true`
(default) keeps one NAT; set `db_multi_az = true` and raise `api_min_count` for production
resilience.
