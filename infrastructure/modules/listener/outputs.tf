output "rule_arn" {
  description = "ARN of the rule."
  value       = "arn:aws:events:us-east-1:${var.account_id}:rule/${var.bus_name}/${var.name}"
}
