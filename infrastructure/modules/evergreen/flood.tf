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
