output "rule_arn" {
  description = "ARN of the rule, already known before the rule exists."
  value       = "arn:aws:events:us-east-1:${var.account_id}:rule/${var.bus_name}/${var.name}"
}
