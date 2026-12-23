<script setup lang="ts">
import { computed } from "vue";
import type { Me } from "@/api/queries";
import CancelPlan from "@/plans/cancel-plan.vue";
import NewPlan from "@/plans/new-plan.vue";
import OtherPlan from "@/plans/other-plan.vue";
import PlanRow from "@/plans/plan-row.vue";
import { FREE, PAID_PLANS } from "@/plans/plans";
import TestCard from "@/plans/test-card.vue";

const { me } = defineProps<{ me: Me }>();
const emit = defineEmits<{ news: [text: string] }>();

const isFree = computed(() => me.plan === "free");
const mayCancel = computed(() => !isFree.value && me.ends_at === null && me.banner === null);
</script>

<template>
  <div>
    <TestCard v-if="isFree" class="mb-7">Stripe asks for a card on the next page.</TestCard>
    <ul>
      <PlanRow :is-current="isFree" :plan="FREE">
        <template #controls>
          <CancelPlan v-if="mayCancel" :me="me" @news="emit('news', $event)" />
        </template>
      </PlanRow>
      <template v-for="plan in PAID_PLANS" :key="plan.id">
        <NewPlan v-if="isFree" :me="me" :plan="plan" />
        <OtherPlan
          v-else
          :key="[me.plan, me.seats, me.status].join()"
          :me="me"
          :plan="plan"
          @news="emit('news', $event)"
        />
      </template>
    </ul>
  </div>
</template>
