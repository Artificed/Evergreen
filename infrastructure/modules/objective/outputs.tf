output "goal" {
  description = "Share of all events that have to be good."
  value       = var.goal
}

output "namespace" {
  description = "Namespace of the metric."
  value       = var.namespace
}

output "metric" {
  description = "Name of the metric that is 1 for a good event and 0 for a bad one."
  value       = var.metric
}

output "burn_rate" {
  description = "Metric math for the burn rate, with the number of events as total and their sum as good."
  value       = local.burn_rate
}

output "alarms" {
  description = "Names of the alarms, if there are any."
  value       = values(aws_cloudwatch_metric_alarm.budget)[*].alarm_name
}
