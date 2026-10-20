variable "aws_region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name, used in resource names and tags."
  type        = string
  default     = "production"
}

variable "name" {
  description = "Name prefix for resources."
  type        = string
  default     = "agent-factory"
}

# ── Network ────────────────────────────────────────────────────────────────────
variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "az_count" {
  description = "Availability zones to spread subnets over (2 or 3)."
  type        = number
  default     = 2
  validation {
    condition     = var.az_count >= 2 && var.az_count <= 3
    error_message = "az_count must be 2 or 3."
  }
}

variable "single_nat_gateway" {
  description = "One NAT gateway for all AZs (cheaper) instead of one per AZ (more resilient)."
  type        = bool
  default     = true
}

# ── Domain / TLS ───────────────────────────────────────────────────────────────
variable "domain_name" {
  description = "Public hostname for the console, e.g. agents.example.com."
  type        = string
}

variable "route53_zone_id" {
  description = "Hosted zone for domain_name. When set, an alias record and (if certificate_arn is empty) a validated ACM certificate are created."
  type        = string
  default     = ""
}

variable "certificate_arn" {
  description = "Existing ACM certificate for domain_name. Leave empty to create one via route53_zone_id."
  type        = string
  default     = ""
}

# ── Data stores ────────────────────────────────────────────────────────────────
variable "db_instance_class" {
  type    = string
  default = "db.t4g.small"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 20
}

variable "db_max_allocated_storage_gb" {
  type    = number
  default = 200
}

variable "db_multi_az" {
  type    = bool
  default = false
}

variable "db_backup_retention_days" {
  type    = number
  default = 7
}

variable "db_deletion_protection" {
  type    = bool
  default = true
}

variable "cache_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "cache_engine" {
  description = "ElastiCache engine: valkey (Redis-compatible, recommended) or redis."
  type        = string
  default     = "valkey"
}

variable "cache_engine_version" {
  type    = string
  default = "8.0"
}

# ── Services ───────────────────────────────────────────────────────────────────
variable "api_min_count" {
  type    = number
  default = 1
}

variable "api_max_count" {
  type    = number
  default = 4
}

variable "web_min_count" {
  type    = number
  default = 1
}

variable "web_max_count" {
  type    = number
  default = 4
}

variable "worker_min_count" {
  type    = number
  default = 1
}

variable "worker_max_count" {
  type    = number
  default = 6
}

variable "image_tag" {
  description = "Image tag used for the first task definitions. Deploys from GitHub Actions replace it with the commit SHA."
  type        = string
  default     = "bootstrap"
}

variable "log_retention_days" {
  type    = number
  default = 30
}

# ── Application configuration (non-secret) ─────────────────────────────────────
variable "llm_provider" {
  description = "anthropic or openai_compatible (Ollama is not run on AWS)."
  type        = string
  default     = "anthropic"
  validation {
    condition     = contains(["anthropic", "openai_compatible"], var.llm_provider)
    error_message = "llm_provider must be anthropic or openai_compatible on AWS."
  }
}

variable "openai_compat_base_url" {
  type    = string
  default = ""
}

variable "research_model" {
  description = "Model id for research and agent work, e.g. claude-sonnet-5-5."
  type        = string
}

variable "verifier_model" {
  description = "Model id for claim verification; may be stronger than research_model."
  type        = string
  default     = ""
}

variable "embedding_provider" {
  type    = string
  default = "voyage"
}

variable "search_provider" {
  type    = string
  default = "tavily"
}

variable "extract_provider" {
  type    = string
  default = "firecrawl"
}

# ── CI/CD ──────────────────────────────────────────────────────────────────────
variable "github_repository" {
  description = "owner/repo allowed to deploy through GitHub OIDC."
  type        = string
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub OIDC provider. Set false if it already exists."
  type        = bool
  default     = true
}

variable "alarm_email" {
  description = "Email subscribed to CloudWatch alarms (confirm the subscription email). Empty to skip."
  type        = string
  default     = ""
}
