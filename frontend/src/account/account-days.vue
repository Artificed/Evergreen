<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed, provide, reactive, toRef } from "vue";
import { RouterView, useRoute } from "vue-router";
import { ACCOUNT } from "@/account/account-context";
import AccountSummary from "@/account/account-summary.vue";
import { useNews } from "@/account/use-news";
import { type Me, timelineQuery } from "@/api/queries";
import { layOutDays, toDay } from "@/chart/days";
import StepChart from "@/chart/step-chart.vue";
import { formatLongDay } from "@/lib/format";
import TestCard from "@/plans/test-card.vue";
import TimeMachine from "@/time/time-machine.vue";
import { inOrder } from "@/timeline/happenings";

const { me } = defineProps<{ me: Me }>();

const route = useRoute();
const { news, waitFor } = useNews(() => me);
const { state: timeline } = useQuery(() => ({ ...timelineQuery(me.version), select: inOrder }));

const days = computed(() => layOutDays(me, timeline.data ?? []));
const needsCard = computed(() => me.banner !== null || me.next_payment_fails);

provide(ACCOUNT, reactive({ me: toRef(() => me), timeline, waitFor }));
</script>

<template>
  <main class="page-width pb-24">
    <AccountSummary :me="me" :news="news" @news="waitFor" />
    <StepChart
      :days="days"
      :label="`Your days. Today is ${formatLongDay(me.now)}`"
      :linked="route.name === 'account'"
      :moving-to="me.moving_to ? toDay(me.moving_to) : null"
      caption="Solid is what happened. Dashed is what comes next if nothing changes."
    />
    <TimeMachine v-if="me.plan !== 'free'" :me="me" />
    <TestCard v-if="needsCard" class="mt-9">
      Stripe asks for your new card on its own page.
    </TestCard>
    <div class="pt-[clamp(2.75rem,5vw,4.25rem)]"><RouterView /></div>
  </main>
</template>
