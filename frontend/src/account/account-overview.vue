<script setup lang="ts">
import { useAccount } from "@/account/account-context";
import EmailInbox from "@/account/email-inbox.vue";
import FeatureList from "@/account/feature-list.vue";
import InvoiceList from "@/account/invoice-list.vue";
import AskAssistant from "@/assistant/ask-assistant.vue";
import BreakIt from "@/experiments/break-it.vue";
import PlanList from "@/plans/plan-list.vue";
import EventLedger from "@/timeline/event-ledger.vue";
import LoadedSection from "@/ui/loaded-section.vue";

const account = useAccount();
</script>

<template>
  <div
    class="grid gap-x-15 gap-y-14 pt-[clamp(2.75rem,5vw,4.25rem)] xl:grid-cols-[minmax(0,1fr)_19rem]"
  >
    <div class="grid min-w-0 content-start gap-14">
      <section v-if="account.me.plan === 'free'">
        <h2 class="text-section">Pick a plan</h2>
        <PlanList :me="account.me" class="mt-4" @news="account.waitFor" />
      </section>
      <AskAssistant />
      <section>
        <h2 class="text-section">What happened</h2>
        <LoadedSection v-slot="{ data: happenings }" :query="account.timeline" height="mt-4 h-40">
          <template v-if="happenings.length > 0">
            <p class="mt-3 max-w-[38em]">
              Stripe tells Evergreen about every payment and change with a short message called an
              event, and often sends several about the same thing. Evergreen asks Stripe for the
              latest state each time, so the first event to arrive makes the change.
            </p>
            <BreakIt :me="account.me" class="mt-7" />
            <EventLedger :happenings="happenings" class="mt-9" has-inbox />
          </template>
          <p v-else class="mt-3">
            Nothing yet. Pick a plan, and everything Stripe sends shows up here.
          </p>
        </LoadedSection>
      </section>
    </div>
    <div class="grid min-w-0 content-start gap-11">
      <section>
        <h2 class="text-section">What you can use</h2>
        <FeatureList :me="account.me" class="mt-4" />
      </section>
      <section>
        <h2 class="text-section">Inbox</h2>
        <EmailInbox :version="account.me.version" />
      </section>
      <section>
        <h2 class="text-section">Invoices</h2>
        <InvoiceList :me="account.me" />
      </section>
    </div>
  </div>
</template>
