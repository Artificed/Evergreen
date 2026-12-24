locals {
  functions = {
    api        = module.api
    assistant  = module.assistant
    canary     = module.canary
    cleanup    = module.cleanup
    collector  = module.collector
    notifier   = module.notifier
    processor  = module.processor
    publisher  = module.publisher
    reconciler = module.reconciler
    refunder   = module.refunder
    reminder   = module.reminder
    reporter   = module.reporter
    timer      = module.timer
    watcher    = module.watcher
    webhook    = module.webhook
  }
}

module "rollout" {
  source = "../rollout"

  account_id  = var.account_id
  name        = "${local.name}-rollout"
  boundary    = local.boundary
  functions   = { for group, function in local.functions : group => function.name }
  release     = var.release
  canary      = !local.is_preview
  namespace   = local.metrics_namespace
  runbook_url = "${local.runbook}#rollout"
}
