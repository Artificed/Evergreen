output "application" {
  description = "Name of the CodeDeploy application."
  value       = aws_codedeploy_app.this.name
}

output "alarm" {
  description = "Name of the alarm that brings the old release back. A release that gets all the traffic at once has none."
  value       = one(aws_cloudwatch_metric_alarm.errors[*].alarm_name)
}
