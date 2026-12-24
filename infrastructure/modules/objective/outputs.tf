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

output "speed" {
  description = "Calculation that says how many times too fast the error budget is used. It needs the number of events as total and their sum as good."
  value       = local.speed
}

output "alarms" {
  description = "Names of the alarms, if there are any."
  value       = values(aws_cloudwatch_metric_alarm.budget)[*].alarm_name
}
