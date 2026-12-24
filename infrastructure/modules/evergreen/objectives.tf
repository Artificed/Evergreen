locals {
  objectives = {
    webhooks = {
      promise = "99.9% of the valid webhooks get a 200"
      goal    = 0.999
      metric  = "WebhooksAnswered"
      log     = module.http_api.access_log_name
      good    = "{ $.route = \"POST /webhooks/stripe\" && $.status = \"200\" }"
      bad     = "{ $.route = \"POST /webhooks/stripe\" && ($.status = \"429\" || $.status = \"5*\") }"
    }
    changes = {
      promise = "99.5% of the events change the access of their customer within 60 seconds"
      goal    = 0.995
      metric  = "EventsApplied"
      log     = "/aws/lambda/${module.processor.name}"
      good    = "{ $.message = \"Handled an event\" && $.seconds <= 60 }"
      bad     = "{ ($.message = \"Handled an event\" && $.seconds > 60 && $.tries <= 3) || ($.message = \"Could not apply an event\" && $.tries = 3) }"
    }
    access = {
      promise = "99% of the access checks answer in less than 200 milliseconds"
      goal    = 0.99
      metric  = "AccessChecked"
      log     = module.http_api.access_log_name
      good    = "{ $.route = \"GET /v1/access/*\" && $.status = \"200\" && $.latency < 200 }"
      bad     = "{ $.route = \"GET /v1/access/*\" && ($.status = \"429\" || $.status = \"5*\" || ($.status = \"200\" && $.latency >= 200)) }"
    }
  }
}

module "objective" {
  source   = "../objective"
  for_each = { for name, objective in local.objectives : name => objective if !local.is_preview }

  name             = "${local.name}-${each.key}"
  promise          = each.value.promise
  goal             = each.value.goal
  namespace        = local.metrics_namespace
  metric           = each.value.metric
  log_group_name   = each.value.log
  good             = each.value.good
  bad              = each.value.bad
  alarms           = var.environment_type == "production"
  alarm_topic_arns = local.alarm_topic_arns
  runbook_url      = "${local.runbook}#webhooks-changes-and-access"
}
