output "name" {
  description = "Name of the schedule and its group."
  value       = aws_scheduler_schedule.this.name
}
