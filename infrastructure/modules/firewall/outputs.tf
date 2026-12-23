output "arn" {
  description = "ARN that the site needs to use the firewall."
  value       = aws_wafv2_web_acl.this.arn
}
