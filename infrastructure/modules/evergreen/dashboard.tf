locals {
  alarms = sort(compact(concat(
    aws_cloudwatch_metric_alarm.assistant_budget[*].alarm_name,
    aws_cloudwatch_metric_alarm.assistant_failures[*].alarm_name,
    aws_cloudwatch_metric_alarm.canary[*].alarm_name,
    aws_cloudwatch_metric_alarm.cleanup[*].alarm_name,
    aws_cloudwatch_metric_alarm.crashes[*].alarm_name,
    aws_cloudwatch_metric_alarm.demo_accounts[*].alarm_name,
    aws_cloudwatch_metric_alarm.failures[*].alarm_name,
    aws_cloudwatch_metric_alarm.flood[*].alarm_name,
    aws_cloudwatch_metric_alarm.notifier[*].alarm_name,
    aws_cloudwatch_metric_alarm.reconciler[*].alarm_name,
    aws_cloudwatch_metric_alarm.server_errors[*].alarm_name,
    aws_cloudwatch_metric_alarm.unpublished[*].alarm_name,
    flatten(values(module.objective)[*].alarms),
    [module.events.alarm, module.questions.alarm, module.rollout.alarm],
  )))

  objective_titles = {
    webhooks = "Webhooks with a 200"
    changes  = "Events applied within 60 seconds"
    access   = "Access checks in less than 200 ms"
  }

  queues = {
    "Events"           = "${local.name}-events.fifo"
    "Questions"        = "${local.name}-questions.fifo"
    "Failed events"    = "${local.name}-events-dead-letters.fifo"
    "Failed questions" = "${local.name}-questions-dead-letters.fifo"
    "Failed for good"  = local.failures
    "Not published"    = local.unpublished
  }

  graphs = [
    {
      title  = "SLIs by hour"
      stat   = "Average"
      period = 3600
      lines  = []
      metrics = [
        for name, objective in module.objective :
        [objective.namespace, objective.metric, { label = local.objective_titles[name] }]
      ]
    },
    {
      title  = "Error budget burn rate, by hour"
      stat   = "Sum"
      period = 3600
      lines  = [{ label = "Fast alarm", value = 14.4 }]
      metrics = concat([], [
        for name, objective in module.objective : [
          [objective.namespace, objective.metric, { id = "total_${name}", stat = "SampleCount", visible = false }],
          [objective.namespace, objective.metric, { id = "good_${name}", visible = false }],
          [{
            label      = local.objective_titles[name]
            expression = replace(replace(objective.burn_rate, "total", "total_${name}"), "good", "good_${name}")
          }],
        ]
      ]...)
    },
    {
      title  = "Queue depth"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = concat(
        [for label, queue in local.queues : ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", queue, { label = label }]],
        [["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", local.queues["Events"], { label = "Events in flight" }]],
      )
    },
    {
      title  = "Age of the oldest message, in seconds"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = [
        for label in ["Events", "Questions"] :
        ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", local.queues[label], { label = label }]
      ]
    },
    {
      title   = "Errors by function"
      stat    = "Sum"
      period  = 300
      lines   = []
      metrics = [for name, function in local.functions : ["AWS/Lambda", "Errors", "FunctionName", function.name, { label = name }]]
    },
    {
      title   = "Function duration, p95 in ms"
      stat    = "p95"
      period  = 300
      lines   = []
      metrics = [for name in ["api", "assistant", "processor", "webhook"] : ["AWS/Lambda", "Duration", "FunctionName", local.functions[name].name, { label = name }]]
    },
    {
      title  = "Concurrent executions and throttles"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = [
        ["AWS/Lambda", "ConcurrentExecutions", { label = "Concurrent executions" }],
        ["AWS/Lambda", "Throttles", { label = "Throttles", stat = "Sum" }],
      ]
    },
    {
      title  = "Assistant budget used and failed questions"
      stat   = "Maximum"
      period = 3600
      lines  = [{ label = "Alarm", value = 0.8 }]
      metrics = [
        [local.metrics_namespace, "AssistantBudgetUsed", { label = "Budget used" }],
        [local.metrics_namespace, "AssistantFailures", { label = "Failed questions", stat = "Sum", yAxis = "right" }],
      ]
    },
    {
      title   = "Differences from Stripe, by day"
      stat    = "Sum"
      period  = 86400
      lines   = []
      metrics = [[local.metrics_namespace, "Differences", { label = "Different or not compared" }]]
    },
  ]

  latencies = [
    {
      title  = "Webhook latency in ms"
      log    = module.http_api.access_log_name
      filter = "route = 'POST /webhooks/stripe' and status = '200'"
      field  = "latency"
    },
    {
      title  = "Time until an event is applied, in seconds"
      log    = "/aws/lambda/${module.processor.name}"
      filter = "message = 'Handled an event' and ispresent(seconds)"
      field  = "seconds"
    },
    {
      title  = "Access check latency in ms"
      log    = module.http_api.access_log_name
      filter = "route = 'GET /v1/access/{feature}' and status = '200'"
      field  = "latency"
    },
  ]
}

resource "aws_cloudwatch_dashboard" "overview" {
  count = local.is_preview ? 0 : 1

  dashboard_name = "${local.name}-overview"

  dashboard_body = jsonencode({
    start          = "-P1D"
    periodOverride = "inherit"

    widgets = concat(
      [{
        type   = "alarm"
        width  = 24
        height = 5

        properties = {
          title  = "Alarms"
          sortBy = "stateUpdatedTimestamp"
          alarms = [for alarm in local.alarms : "arn:aws:cloudwatch:us-east-1:${var.account_id}:alarm:${alarm}"]
        }
      }],
      [for latency in local.latencies : {
        type   = "log"
        width  = 8
        height = 6

        properties = {
          title  = latency.title
          region = "us-east-1"
          view   = "timeSeries"
          query  = "SOURCE '${latency.log}' | filter ${latency.filter}\n| stats pct(${latency.field}, 50) as median, pct(${latency.field}, 95) as p95 by bin(1h)"
        }
      }],
      [for graph in local.graphs : {
        type   = "metric"
        width  = 8
        height = 6

        properties = {
          title       = graph.title
          region      = "us-east-1"
          view        = "timeSeries"
          stat        = graph.stat
          period      = graph.period
          metrics     = graph.metrics
          annotations = { horizontal = graph.lines }
        }
      }],
    )
  })
}
