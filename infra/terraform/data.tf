# ── PostgreSQL 16 with pgvector ────────────────────────────────────────────────
# The first migration runs `CREATE EXTENSION IF NOT EXISTS vector`, which RDS allows for the
# master user. LangGraph checkpoint tables are created by `agent-factory migrate` on API start.

resource "aws_db_subnet_group" "main" {
  name       = local.prefix
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_parameter_group" "postgres16" {
  name   = "${local.prefix}-pg16"
  family = "postgres16"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  parameter {
    name  = "log_min_duration_statement"
    value = "1000"
  }
}

resource "random_password" "db" {
  length  = 40
  special = false
}

resource "aws_db_instance" "main" {
  identifier                   = local.prefix
  engine                       = "postgres"
  engine_version               = "16"
  instance_class               = var.db_instance_class
  allocated_storage            = var.db_allocated_storage_gb
  max_allocated_storage        = var.db_max_allocated_storage_gb
  storage_type                 = "gp3"
  storage_encrypted            = true
  db_name                      = "agentfactory"
  username                     = "agentfactory"
  password                     = random_password.db.result
  db_subnet_group_name         = aws_db_subnet_group.main.name
  vpc_security_group_ids       = [aws_security_group.data.id]
  parameter_group_name         = aws_db_parameter_group.postgres16.name
  multi_az                     = var.db_multi_az
  backup_retention_period      = var.db_backup_retention_days
  auto_minor_version_upgrade   = true
  deletion_protection          = var.db_deletion_protection
  skip_final_snapshot          = false
  final_snapshot_identifier    = "${local.prefix}-final"
  copy_tags_to_snapshot        = true
  performance_insights_enabled = true
  publicly_accessible          = false
}

# ── Redis-compatible cache (queue, pub/sub, rate limits) ───────────────────────

resource "aws_elasticache_subnet_group" "main" {
  name       = local.prefix
  subnet_ids = aws_subnet.private[*].id
}

resource "random_password" "cache" {
  length  = 48
  special = false
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id       = local.prefix
  description                = "Agent Factory queue, events and rate limits"
  engine                     = var.cache_engine
  engine_version             = var.cache_engine_version
  node_type                  = var.cache_node_type
  num_cache_clusters         = 1
  port                       = 6379
  subnet_group_name          = aws_elasticache_subnet_group.main.name
  security_group_ids         = [aws_security_group.data.id]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token                 = random_password.cache.result
  automatic_failover_enabled = false
  snapshot_retention_limit   = 1
  apply_immediately          = true
}

# ── Secrets ────────────────────────────────────────────────────────────────────
# Infra secret: fully managed here, rotated by re-applying.
# Provider secret: created with empty keys; the operator fills it (it is never in Terraform state
# after creation). Keys can also be stored from the console's Settings screen instead.

resource "random_id" "session_secret" {
  byte_length = 32
}

resource "random_id" "data_encryption_key" {
  byte_length = 32
}

resource "random_password" "telegram_webhook" {
  length  = 48
  special = false
}

resource "aws_secretsmanager_secret" "infra" {
  name                    = "${var.name}/${var.environment}/infra"
  description             = "Agent Factory: database/cache URLs and application keys"
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "infra" {
  secret_id = aws_secretsmanager_secret.infra.id
  secret_string = jsonencode({
    DATABASE_URL            = "postgresql://${aws_db_instance.main.username}:${random_password.db.result}@${aws_db_instance.main.address}:${aws_db_instance.main.port}/${aws_db_instance.main.db_name}?sslmode=require"
    REDIS_URL               = "rediss://:${random_password.cache.result}@${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
    SESSION_SECRET          = random_id.session_secret.hex
    DATA_ENCRYPTION_KEY     = random_id.data_encryption_key.hex
    TELEGRAM_WEBHOOK_SECRET = random_password.telegram_webhook.result
  })
}

resource "aws_secretsmanager_secret" "providers" {
  name                    = "${var.name}/${var.environment}/providers"
  description             = "Agent Factory: model, search and Telegram API keys (fill in after apply)"
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "providers" {
  secret_id = aws_secretsmanager_secret.providers.id
  # Every key must exist for ECS to start tasks; empty values mean "not configured".
  secret_string = jsonencode({
    ANTHROPIC_API_KEY     = ""
    OPENAI_COMPAT_API_KEY = ""
    VOYAGE_API_KEY        = ""
    TAVILY_API_KEY        = ""
    FIRECRAWL_API_KEY     = ""
    TELEGRAM_BOT_TOKEN    = ""
    LANGSMITH_API_KEY     = ""
  })

  lifecycle {
    ignore_changes = [secret_string]
  }
}
