output "console_url" {
  value = "https://${var.domain_name}"
}

output "alb_dns_name" {
  description = "Point domain_name here (CNAME/alias) if Route 53 is not managed by this stack."
  value       = aws_lb.main.dns_name
}

output "provider_secret_name" {
  description = "Fill model/search/Telegram keys here after the first apply."
  value       = aws_secretsmanager_secret.providers.name
}

# Repository variables the deploy workflow reads. Apply them with infra/terraform/sync-github-vars.sh.
output "github_variables" {
  value = {
    AWS_REGION             = var.aws_region
    AWS_DEPLOY_ROLE_ARN    = aws_iam_role.deploy.arn
    ECS_CLUSTER            = aws_ecs_cluster.main.name
    ECR_REPO_BACKEND       = aws_ecr_repository.app["backend"].name
    ECR_REPO_FRONTEND      = aws_ecr_repository.app["frontend"].name
    EXECUTION_ROLE_ARN     = aws_iam_role.execution.arn
    TASK_ROLE_ARN          = aws_iam_role.task.arn
    INFRA_SECRET_ARN       = aws_secretsmanager_secret.infra.arn
    PROVIDER_SECRET_ARN    = aws_secretsmanager_secret.providers.arn
    LOG_GROUP              = aws_cloudwatch_log_group.app.name
    PUBLIC_BASE_URL        = "https://${var.domain_name}"
    API_INTERNAL_URL       = "http://api:8000"
    LLM_PROVIDER           = var.llm_provider
    OPENAI_COMPAT_BASE_URL = var.openai_compat_base_url
    RESEARCH_MODEL         = var.research_model
    VERIFIER_MODEL         = var.verifier_model
    EMBEDDING_PROVIDER     = var.embedding_provider
    SEARCH_PROVIDER        = var.search_provider
    EXTRACT_PROVIDER       = var.extract_provider
  }
}
