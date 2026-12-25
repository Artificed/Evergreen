locals {
  objectives = {
    webhooks = {
      description  = "99.9% of the valid webhooks get a 200"
      target       = 0.999
      metric       = "WebhooksAnswered"
      log          = module.http_api.access_log_name
      good_pattern = "{ $.route = \"POST /webhooks/stripe\" && $.status = \"200\" }"
      bad_pattern  = "{ $.route = \"POST /webhooks/stripe\" && ($.status = \"429\" || $.status = \"5*\") }"
    }
    changes = {
      description  = "99.5% of the events are applied within 60 seconds"
      target       = 0.995
      metric       = "EventsApplied"
      log          = "/aws/lambda/${module.processor.name}"
      good_pattern = "{ $.message = \"Handled an event\" && $.seconds <= 60 }"
      bad_pattern  = "{ ($.message = \"Handled an event\" && $.seconds > 60 && $.tries <= 3) || ($.message = \"Could not apply an event\" && $.tries = 3) }"
    }
    access = {
      description  = "99% of the access checks answer in less than 200 milliseconds"
      target       = 0.99
      metric       = "AccessChecked"
      log          = module.http_api.access_log_name
      good_pattern = "{ $.route = \"GET /v1/access/*\" && $.status = \"200\" && $.latency < 200 }"
      bad_pattern  = "{ $.route = \"GET /v1/access/*\" && ($.status = \"429\" || $.status = \"5*\" || ($.status = \"200\" && $.latency >= 200)) }"
    }
  }
}

module "objective" {
  source   = "../objective"
  for_each = { for name, objective in local.objectives : name => objective if !local.is_preview }

  name             = "${local.name}-${each.key}"
  description      = each.value.description
  target           = each.value.target
  namespace        = local.metrics_namespace
  metric           = each.value.metric
  log_group_name   = each.value.log
  good_pattern     = each.value.good_pattern
  bad_pattern      = each.value.bad_pattern
  alarms           = var.environment_type == "production"
  alarm_topic_arns = local.alarm_topic_arns
  runbook_url      = "${local.runbook}#webhooks-changes-and-access"
}
