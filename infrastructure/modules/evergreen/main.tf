locals {
  name       = "evergreen-${var.environment}"
  boundary   = "evergreen-boundary-${var.environment_type}"
  is_preview = var.environment_type == "preview"
  group      = var.environment_type == "production" ? "production" : "nonproduction"
  openapi    = jsondecode(file("${var.artifacts}/openapi.json"))
  runbook    = "https://github.com/Artificed/Evergreen/blob/main/docs/runbook.md"

  metrics_namespace = "Evergreen/${var.environment}"

  operator_page = "${module.site.url}/operator"

  alarm_topic_arns = local.is_preview ? [] : ["arn:aws:sns:us-east-1:${var.account_id}:evergreen-alerts-${local.group}"]

  operations = merge([
    for path, methods in local.openapi.paths : {
      for method, operation in methods : "${upper(method)} ${path}" => operation
    }
  ]...)

  roles = {
    for route, operation in local.operations :
    route => try(flatten([for allowed in operation.security : keys(allowed)]), ["operator"])
  }

  limits = {
    strict  = { requests_per_second = 5, burst = 10 }
    default = { requests_per_second = 20, burst = 40 }
  }

  api_routes = {
    for route, roles in local.roles : route => merge(
      { roles = roles },
      local.limits[length(roles) == 0 && !startswith(route, "GET ") ? "strict" : "default"],
    )
  }
}

data "aws_kms_key" "data" {
  key_id = "alias/evergreen-${local.group}"
}

resource "aws_lambda_layer_version" "libraries" {
  layer_name               = "${local.name}-libraries"
  filename                 = "${var.artifacts}/libraries.zip"
  source_code_hash         = filebase64sha256("${var.artifacts}/libraries.zip")
  compatible_runtimes      = ["python3.14"]
  compatible_architectures = ["arm64"]
}

module "table" {
  source = "../table"

  account_id    = var.account_id
  name          = "${local.name}-app"
  key_arn       = data.aws_kms_key.data.arn
  protected     = !local.is_preview
  sort_key      = true
  listed_values = jsondecode(file("${path.module}/listed-values.json"))
  stream        = true
}

moved {
  from = module.answers
  to   = module.idempotency
}

module "idempotency" {
  source = "../table"

  account_id = var.account_id
  name       = "${local.name}-idempotency"
  key_arn    = data.aws_kms_key.data.arn
  protected  = !local.is_preview
  sort_key   = false
  stream     = false
}

module "login" {
  source = "../login"

  name          = "${local.name}-users"
  protected     = !local.is_preview
  operator_page = local.operator_page
}

module "events" {
  source = "../event-queue"

  account_id                 = var.account_id
  name                       = "${local.name}-events"
  key_arn                    = data.aws_kms_key.data.arn
  visibility_timeout_seconds = 6 * local.processor_timeout_seconds
  max_receive_count          = 100
  alarm_topic_arns           = local.alarm_topic_arns
  runbook_url                = "${local.runbook}#events-dead-letters"
}

module "http_api" {
  source = "../http-api"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  name               = "${local.name}-http"
  login              = module.login
  log_retention_days = var.log_retention_days

  functions = {
    api = {
      name       = module.api.name
      alias      = module.api.alias
      invoke_arn = module.api.invoke_arn
      routes     = local.api_routes
    }
    webhook = {
      name       = module.webhook.name
      alias      = module.webhook.alias
      invoke_arn = module.webhook.invoke_arn
      routes = {
        "POST /webhooks/stripe" = {
          roles               = []
          requests_per_second = try(2 * var.load_test.webhooks_per_second, 50)
          burst               = try(4 * var.load_test.webhooks_per_second, 100)
        }
      }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "flood" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-flood"
  alarm_description   = "The API got more than 2,500 requests in 5 minutes, 3 times in a row. Runbook: ${local.runbook}#flood"
  namespace           = "AWS/ApiGateway"
  metric_name         = "Count"
  statistic           = "Sum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 2500
  period              = 300
  evaluation_periods  = 3
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
  ok_actions          = local.alarm_topic_arns

  dimensions = {
    ApiId = module.http_api.id
  }
}

resource "aws_cloudwatch_metric_alarm" "server_errors" {
  count = local.is_preview ? 0 : 1

  alarm_name          = "${local.name}-server-errors"
  alarm_description   = "The API answered with a server error 3 times in 15 minutes. Runbook: ${local.runbook}#server-errors"
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  statistic           = "Sum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  period              = 900
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_topic_arns
  ok_actions          = local.alarm_topic_arns

  dimensions = {
    ApiId = module.http_api.id
  }
}

module "firewall" {
  source = "../firewall"
  count  = local.is_preview ? 0 : 1

  name = "${local.name}-site"
}

resource "aws_pricingplanmanager_subscription" "site" {
  count = local.is_preview ? 0 : 1

  plan_family   = "CloudFront"
  plan_tier     = "FREE"
  resource_arns = [module.site.arn, module.firewall[0].arn]
}

module "site" {
  source = "../site"

  account_id            = var.account_id
  name                  = local.name
  artifacts             = var.artifacts
  api_url               = module.http_api.url
  origin_secret_version = var.origin_secret_version
  firewall_arn          = one(module.firewall[*].arn)
  protected             = !local.is_preview
}
