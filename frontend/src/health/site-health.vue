<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { operatorQuery } from "@/api/queries";
import { describeHealth } from "@/health/describe-health";
import LastComparison from "@/health/last-comparison.vue";
import ObjectiveEntry from "@/health/objective-entry.vue";
import { healthQuery } from "@/health/queries";
import WarningList from "@/health/warning-list.vue";
import { useNow } from "@/lib/use-now";
import BackLink from "@/operator/back-link.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import PageTitle from "@/ui/page-title.vue";

const NAMES = {
  loading: "Loading the health of the site",
  trouble: "The health of the site couldn't be loaded",
};

const { state: operator } = useQuery(operatorQuery);
const { state: health } = useQuery(() => ({
  ...healthQuery(operator.data === true),
  enabled: operator.status !== "pending",
}));
const now = useNow();
</script>

<template>
  <LoadedPage
    v-slot="{ data: { alarms, checked_at, comparison, objectives } }"
    :names="NAMES"
    :query="health"
  >
    <main class="page-width pb-24">
      <PageTitle
        v-bind="describeHealth({ alarms, checked_at, comparison, objectives }, now)"
        tab="Health of the site"
      >
        <BackLink look="plain" />
      </PageTitle>
      <div class="grid max-w-4xl gap-14 pt-4">
        <WarningList v-if="alarms.length > 0" :alarms="alarms" />
        <section v-if="checked_at && objectives.length > 0">
          <h2 class="text-section">Service levels</h2>
          <p class="mt-3 max-w-[38em]">
            The last 30 days. A red bar is a day that missed the goal, and an empty one had nothing
            to measure.
          </p>
          <ul class="mt-6">
            <li
              v-for="objective in objectives"
              :key="objective.name"
              class="border-t border-ink pt-4 pb-8"
            >
              <ObjectiveEntry :objective="objective" :until="checked_at" />
            </li>
          </ul>
        </section>
        <LastComparison :comparison="comparison" />
      </div>
    </main>
  </LoadedPage>
</template>
