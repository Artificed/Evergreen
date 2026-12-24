locals {
  patterns = jsondecode(file("${path.module}/listeners.json"))

  listeners = {
    collector = { function = module.collector, description = "Pays a late invoice when the customer has a new card." }
    notifier  = { function = module.notifier, description = "Writes the emails about payments, trials and endings." }
    refunder  = { function = module.refunder, description = "Pays a refund back after a person approved it." }
    watcher   = { function = module.watcher, description = "Starts the workflow of a late invoice and ends its waits." }
  }
}

module "listener" {
  source   = "../listener"
  for_each = local.listeners

  account_id   = var.account_id
  name         = "${local.name}-${each.key}"
  description  = each.value.description
  bus_name     = aws_cloudwatch_event_bus.billing.name
  pattern      = jsonencode(local.patterns[each.key])
  function     = each.value.function
  failures_arn = aws_sqs_queue.failures.arn
}
