<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed, provide } from "vue";
import { RouterView, useRoute } from "vue-router";
import { ACCOUNT } from "@/account/account-context";
import AccountSummary from "@/account/account-summary.vue";
import { useNews } from "@/account/use-news";
import { type Me, timelineQuery } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import FloatingChat from "@/assistant/floating-chat.vue";
import { layOutDays, toDay } from "@/chart/days";
import StepChart from "@/chart/step-chart.vue";
import TimeMachine from "@/demo/time-machine.vue";
import { formatLongDay } from "@/lib/format";
import TestCard from "@/plans/test-card.vue";
import { describeEntries } from "@/timeline/entries";

const { me } = defineProps<{ me: Me }>();

const route = useRoute();
const { news, waitFor } = useNews(() => me);
const timeline = useLastLoaded(
  useQuery(() => ({ ...timelineQuery(me.version), select: describeEntries })),
);

const days = computed(() => layOutDays(me, timeline.data ?? []));
const isOverview = computed(() => route.name === "account");
const needsCard = computed(() => me.banner !== null || me.next_payment_fails);

provide(ACCOUNT, {
  get me() {
    return me;
  },
  timeline,
  waitFor,
});
</script>

<template>
  <main class="page-width pb-24">
    <AccountSummary :me="me" :news="news" @news="waitFor" />
    <template v-if="isOverview">
      <StepChart
        :days="days"
        :label="`Your days. Today is ${formatLongDay(me.now)}`"
        :moving-to="me.moving_to ? toDay(me.moving_to) : null"
        linked
      />
      <TimeMachine v-if="me.plan !== 'free'" :me="me" />
    </template>
    <TestCard v-if="needsCard" :class="isOverview ? 'mt-9' : 'mt-2 mb-7'" />
    <RouterView />
  </main>
  <FloatingChat />
</template>
