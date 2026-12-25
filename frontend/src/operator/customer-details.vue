<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { describeCustomer } from "@/account/describe-account";
import FeatureList from "@/account/feature-list.vue";
import { useLastLoaded } from "@/api/use-last-loaded";
import { layOutDays, toDay } from "@/chart/days";
import StepChart from "@/chart/step-chart.vue";
import { formatLongDay } from "@/lib/format";
import BackLink from "@/operator/back-link.vue";
import { shortId } from "@/operator/describe-customer";
import { type CustomerDetails, customerTimelineQuery } from "@/operator/queries";
import WorkflowList from "@/operator/workflow-list.vue";
import { describeEntries } from "@/timeline/entries";
import EventLedger from "@/timeline/event-ledger.vue";
import LoadedSection from "@/ui/loaded-section.vue";
import PageTitle from "@/ui/page-title.vue";

const { customer } = defineProps<{ customer: CustomerDetails }>();

const account = computed(() => customer.account);
const timeline = useLastLoaded(
  useQuery(() => ({
    ...customerTimelineQuery(account.value.id, account.value.version),
    select: describeEntries,
  })),
);
const days = computed(() => layOutDays(account.value, timeline.data ?? []));
const ids = computed(() =>
  [
    { name: "Evergreen", id: account.value.id },
    { name: "Stripe", id: customer.stripe_id },
    { name: "Test clock", id: customer.clock_id },
  ].filter(({ id }) => id),
);
</script>

<template>
  <main class="page-width pb-24">
    <PageTitle v-bind="describeCustomer(account)" :tab="`Customer ${shortId(account.id)}`">
      <BackLink look="plain" />
    </PageTitle>
    <StepChart
      :days="days"
      :label="`The customer's days. Today is ${formatLongDay(account.now)}`"
      :moving-to="account.moving_to ? toDay(account.moving_to) : null"
      linked
    />
    <div
      class="grid gap-x-15 gap-y-14 pt-[clamp(2.75rem,5vw,4.25rem)] xl:grid-cols-[minmax(0,1fr)_19rem]"
    >
      <section class="min-w-0">
        <h2 class="text-section">What happened</h2>
        <LoadedSection v-slot="{ data: entries }" :query="timeline" height="mt-4 h-40">
          <EventLedger v-if="entries.length > 0" :entries="entries" class="mt-6" />
          <p v-else class="mt-3">Stripe hasn't sent anything about this customer.</p>
        </LoadedSection>
      </section>
      <div class="grid min-w-0 content-start gap-11">
        <section>
          <h2 class="text-section">Access</h2>
          <FeatureList :me="account" class="mt-4" />
        </section>
        <section>
          <h2 class="text-section">Workflows</h2>
          <WorkflowList :workflows="customer.workflows" />
        </section>
        <section>
          <h2 class="text-section">IDs</h2>
          <dl class="mt-4 border-b border-rule">
            <div v-for="{ id, name } in ids" :key="name" class="border-t border-rule py-2.5">
              <dt class="text-small text-soft">{{ name }}</dt>
              <dd class="wrap-anywhere">{{ id }}</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  </main>
</template>
