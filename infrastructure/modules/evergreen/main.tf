locals {
  name     = "evergreen-${var.environment}"
  boundary = "evergreen-boundary-${var.environment_type}"
  openapi  = jsondecode(file("${var.artifacts}/openapi.json"))

  api_routes = toset(flatten([
    for path, operations in local.openapi.paths : [
      for method in keys(operations) : "${upper(method)} ${path}"
    ]
  ]))
}

resource "aws_lambda_layer_version" "libraries" {
  layer_name               = "${local.name}-libraries"
  filename                 = "${var.artifacts}/libraries.zip"
  source_code_hash         = filebase64sha256("${var.artifacts}/libraries.zip")
  compatible_runtimes      = ["python3.14"]
  compatible_architectures = ["arm64"]
}

module "api" {
  source = "../function"

  account_id         = var.account_id
  name               = "${local.name}-api"
  boundary           = local.boundary
  package            = "${var.artifacts}/api.zip"
  handler            = "evergreen.api.handler.handler"
  layers             = [aws_lambda_layer_version.libraries.arn]
  memory_mb          = 1024
  timeout_seconds    = 15
  log_retention_days = var.log_retention_days

  environment_variables = {
    ENVIRONMENT             = var.environment
    RELEASE                 = var.release
    POWERTOOLS_SERVICE_NAME = "api"
  }
}

module "http_api" {
  source = "../http-api"

  providers = {
    aws          = aws
    aws.untagged = aws.untagged
  }

  name               = "${local.name}-http"
  log_retention_days = var.log_retention_days

  functions = {
    api = {
      name                = module.api.name
      invoke_arn          = module.api.invoke_arn
      routes              = local.api_routes
      requests_per_second = 20
      burst               = 40
    }
  }
}
