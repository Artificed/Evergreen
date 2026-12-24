locals {
  alarms = sort(compact(concat(
    aws_cloudwatch_metric_alarm.assistant_budget[*].alarm_name,
    aws_cloudwatch_metric_alarm.assistant_failures[*].alarm_name,
    aws_cloudwatch_metric_alarm.canary[*].alarm_name,
    aws_cloudwatch_metric_alarm.cleanup[*].alarm_name,
    aws_cloudwatch_metric_alarm.crashes[*].alarm_name,
    aws_cloudwatch_metric_alarm.failures[*].alarm_name,
    aws_cloudwatch_metric_alarm.flood[*].alarm_name,
    aws_cloudwatch_metric_alarm.reconciler[*].alarm_name,
    aws_cloudwatch_metric_alarm.unpublished[*].alarm_name,
    flatten(values(module.objective)[*].alarms),
    [module.events.alarm, module.questions.alarm, module.rollout.alarm],
  )))
}
