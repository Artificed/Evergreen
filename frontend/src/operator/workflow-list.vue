<script setup lang="ts">
import { describeWorkflow } from "@/operator/describe-customer";
import type { Workflow } from "@/operator/queries";

const { workflows } = defineProps<{ workflows: readonly Workflow[] }>();

const BROKEN = new Set<Workflow["status"]>(["failed", "timed_out", "aborted", "pending_redrive"]);
</script>

<template>
  <p v-if="workflows.length === 0" class="mt-3">
    None is running. One starts when a payment fails, and ends when it's paid or after 7 days.
  </p>
  <ul v-else class="mt-4 border-b border-rule">
    <li
      v-for="workflow in workflows"
      :key="workflow.invoice_id"
      class="border-t border-rule py-2.5"
    >
      <p :class="{ 'text-alarm': BROKEN.has(workflow.status) }">{{ describeWorkflow(workflow) }}</p>
      <p class="text-small wrap-anywhere text-soft">
        For the late invoice {{ workflow.invoice_id }}
      </p>
    </li>
  </ul>
</template>
