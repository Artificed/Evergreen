locals {
  objective_titles = {
    webhooks = "Webhooks with a 200"
    changes  = "Events applied within 60 seconds"
    access   = "Access checks in less than 200 ms"
  }

  waiting_messages = {
    "Events"           = "${local.name}-events.fifo"
    "Questions"        = "${local.name}-questions.fifo"
    "Failed events"    = "${local.name}-events-dead-letters.fifo"
    "Failed questions" = "${local.name}-questions-dead-letters.fifo"
    "Failed for good"  = local.failures
    "Not published"    = local.unpublished
  }

  graphs = [
    {
      title  = "Share that keeps the promise, by hour"
      stat   = "Average"
      period = 3600
      lines  = []
      metrics = [
        for name, objective in module.objective :
        [objective.namespace, objective.metric, { label = local.objective_titles[name] }]
      ]
    },
    {
      title  = "How many times too fast errors use up what 30 days allow, by hour"
      stat   = "Sum"
      period = 3600
      lines  = [{ label = "Fast alarm", value = 14.4 }]
      metrics = concat([], [
        for name, objective in module.objective : [
          [objective.namespace, objective.metric, { id = "total_${name}", stat = "SampleCount", visible = false }],
          [objective.namespace, objective.metric, { id = "good_${name}", visible = false }],
          [{
            label      = local.objective_titles[name]
            expression = replace(replace(objective.speed, "total", "total_${name}"), "good", "good_${name}")
          }],
        ]
      ]...)
    },
    {
      title  = "Messages in the queues"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = concat(
        [for label, queue in local.waiting_messages : ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", queue, { label = label }]],
        [["AWS/SQS", "ApproximateNumberOfMessagesNotVisible", "QueueName", local.waiting_messages["Events"], { label = "Events until their next try" }]],
      )
    },
    {
      title  = "Seconds that the oldest message waits"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = [
        for label in ["Events", "Questions"] :
        ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", local.waiting_messages[label], { label = label }]
      ]
    },
    {
      title   = "Runs that ended with an error"
      stat    = "Sum"
      period  = 300
      lines   = []
      metrics = [for name, function in local.functions : ["AWS/Lambda", "Errors", "FunctionName", function.name, { label = name }]]
    },
    {
      title   = "Milliseconds of a run, 95th percentile"
      stat    = "p95"
      period  = 300
      lines   = []
      metrics = [for name in ["api", "assistant", "processor", "webhook"] : ["AWS/Lambda", "Duration", "FunctionName", local.functions[name].name, { label = name }]]
    },
    {
      title  = "Runs at the same moment in this AWS account, and the ones it refused"
      stat   = "Maximum"
      period = 300
      lines  = []
      metrics = [
        ["AWS/Lambda", "ConcurrentExecutions", { label = "At the same moment" }],
        ["AWS/Lambda", "Throttles", { label = "Refused", stat = "Sum" }],
      ]
    },
    {
      title  = "The assistant: share of the day's money, and questions without an answer"
      stat   = "Maximum"
      period = 3600
      lines  = [{ label = "Alarm", value = 0.8 }]
      metrics = [
        [local.own_metrics, "AssistantBudgetUsed", { label = "Money used" }],
        [local.own_metrics, "AssistantFailures", { label = "Without an answer", stat = "Sum", yAxis = "right" }],
      ]
    },
    {
      title   = "Accounts that were different from Stripe"
      stat    = "Sum"
      period  = 86400
      lines   = []
      metrics = [[local.own_metrics, "Differences", { label = "Different, or not compared" }]]
    },
  ]

  times = [
    {
      title  = "Milliseconds until a webhook gets its 200"
      log    = module.http_api.access_log_name
      filter = "route = 'POST /webhooks/stripe' and status = '200'"
      field  = "latency"
    },
    {
      title  = "Seconds until an event is applied"
      log    = "/aws/lambda/${module.processor.name}"
      filter = "message = 'Handled an event' and ispresent(seconds)"
      field  = "seconds"
    },
    {
      title  = "Milliseconds of an access check"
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
      [for time in local.times : {
        type   = "log"
        width  = 8
        height = 6

        properties = {
          title  = time.title
          region = "us-east-1"
          view   = "timeSeries"
          query  = "SOURCE '${time.log}' | filter ${time.filter}\n| stats pct(${time.field}, 50) as median, pct(${time.field}, 95) as p95 by bin(1h)"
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
