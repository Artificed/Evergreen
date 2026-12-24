output "application" {
  description = "Name of the CodeDeploy application."
  value       = aws_codedeploy_app.this.name
}

output "alarm" {
  description = "Name of the alarm that stops a rollout, if there is one."
  value       = one(aws_cloudwatch_metric_alarm.errors[*].alarm_name)
}
