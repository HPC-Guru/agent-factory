# Offline test of the whole stack with mocked providers (no AWS account needed):
#   terraform init -backend=false && terraform test
# Exercises the real wiring: task definitions rendered from infra/ecs/*.json, secrets, routing,
# autoscaling and the deploy role's trust policy.

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = {
      names = ["us-east-1a", "us-east-1b", "us-east-1c"]
    }
  }
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/mock"
    }
  }
  mock_resource "aws_secretsmanager_secret" {
    defaults = {
      arn = "arn:aws:secretsmanager:us-east-1:123456789012:secret:mock"
    }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      repository_url = "123456789012.dkr.ecr.us-east-1.amazonaws.com/mock"
    }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
    }
  }
  mock_resource "aws_service_discovery_http_namespace" {
    defaults = {
      arn = "arn:aws:servicediscovery:us-east-1:123456789012:namespace/ns-mock"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/mock/1"
      arn_suffix = "targetgroup/mock/1"
    }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/app/mock/1"
      arn_suffix = "app/mock/1"
    }
  }
  mock_resource "aws_lb_listener" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:us-east-1:123456789012:listener/app/mock/1/2"
    }
  }
  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:123456789012:mock"
    }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = {
      arn = "arn:aws:ecs:us-east-1:123456789012:task-definition/mock:1"
    }
  }
}

mock_provider "random" {
  mock_resource "random_password" {
    defaults = {
      result = "MockPasswordMockPasswordMockPasswordMockPassword"
    }
  }
  mock_resource "random_id" {
    defaults = {
      hex = "0000000000000000000000000000000000000000000000000000000000000000"
    }
  }
}

variables {
  domain_name       = "agents.example.com"
  certificate_arn   = "arn:aws:acm:us-east-1:123456789012:certificate/mock"
  research_model    = "claude-sonnet-5-5"
  verifier_model    = "claude-opus-5-5"
  github_repository = "example/agent-factory"
}

run "stack" {
  command = apply

  assert {
    condition     = length(aws_subnet.private) == 2 && length(aws_nat_gateway.main) == 1
    error_message = "Two private subnets behind a single NAT gateway by default"
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app["api"].container_definitions)[0].command == ["api"]
    error_message = "api task runs the api role"
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app["worker"].container_definitions)[0].command == ["worker"]
    error_message = "worker task runs the worker role"
  }

  assert {
    condition = alltrue([
      for e in jsondecode(aws_ecs_task_definition.app["api"].container_definitions)[0].environment :
      e.value == "https://agents.example.com" if e.name == "PUBLIC_BASE_URL"
    ])
    error_message = "PUBLIC_BASE_URL is rendered from domain_name"
  }

  assert {
    condition = contains(
      [for s in jsondecode(aws_ecs_task_definition.app["api"].container_definitions)[0].secrets : s.valueFrom],
      "arn:aws:secretsmanager:us-east-1:123456789012:secret:mock:DATABASE_URL::"
    )
    error_message = "DATABASE_URL comes from the infra secret"
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app["web"].container_definitions)[0].environment[0].value == "http://api:8000"
    error_message = "web proxies to the API over Service Connect"
  }

  assert {
    condition     = endswith(jsondecode(aws_ecs_task_definition.app["web"].container_definitions)[0].image, ":bootstrap")
    error_message = "first task definitions use the bootstrap image tag"
  }

  assert {
    condition = anytrue([
      for c in aws_lb_listener_rule.telegram_webhook.condition :
      length(c.path_pattern) > 0 && one(c.path_pattern).values == toset(["/telegram/webhook"])
    ])
    error_message = "only the Telegram webhook is routed to the API from the internet"
  }

  assert {
    condition     = aws_lb_listener.https.ssl_policy == "ELBSecurityPolicy-TLS13-1-2-2021-06"
    error_message = "HTTPS uses a TLS 1.2+/1.3 policy"
  }

  assert {
    condition     = aws_db_instance.main.storage_encrypted && !aws_db_instance.main.publicly_accessible
    error_message = "Postgres is encrypted and private"
  }

  assert {
    condition     = aws_elasticache_replication_group.main.transit_encryption_enabled
    error_message = "Redis traffic is encrypted"
  }

  assert {
    condition     = aws_appautoscaling_target.service["worker"].max_capacity == 6
    error_message = "workers autoscale up to worker_max_count"
  }

  assert {
    condition     = output.github_variables.ECS_CLUSTER == "agent-factory-production"
    error_message = "deploy variables are exported"
  }
}

run "rejects_ollama_on_aws" {
  command = plan

  variables {
    llm_provider = "ollama"
  }

  expect_failures = [var.llm_provider]
}
