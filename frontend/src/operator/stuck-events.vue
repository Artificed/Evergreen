<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";
import { formatDay, formatTime } from "@/lib/format";
import { shortId } from "@/operator/describe-customer";
import { countStuck, groupByCustomer, reasonOf, type Stuck } from "@/operator/describe-events";
import SendBack from "@/operator/send-back.vue";
import EventName from "@/timeline/event-name.vue";

const { stuck } = defineProps<{ stuck: Stuck }>();

const unexplained = computed(() => (stuck.more ? 0 : countStuck(stuck) - stuck.events.length));
</script>

<template>
  <section>
    <h2 class="text-section">Stuck events</h2>
    <p class="mt-3 max-w-[38em]">
      An event that fails three times stops here. What it changes is missing until it works.
      <template v-if="!stuck.queue">Only an operator can send it back.</template>
    </p>
    <SendBack v-if="stuck.queue" :events="stuck.events" :queue="stuck.queue" />
    <ul class="mt-6">
      <li
        v-for="{ customerId, events } in groupByCustomer(stuck.events)"
        :key="customerId ?? 'unknown'"
        class="grid gap-x-8 gap-y-2.5 border-t border-ink pt-4 pb-5 md:grid-cols-[7rem_1fr]"
      >
        <h3 class="text-entry font-normal">
          <RouterLink v-if="customerId" :to="`/operator/customers/${customerId}`">
            {{ shortId(customerId) }}
          </RouterLink>
          <template v-else>Unknown customer</template>
        </h3>
        <ul class="grid gap-5">
          <li v-for="event in events" :key="event.id" class="wrap-anywhere">
            <h4><EventName :name="event.type" /></h4>
            <p>{{ reasonOf(event) }}</p>
            <p class="text-small text-soft">
              Try {{ event.tries }} failed on {{ formatDay(event.failed_at) }} at
              {{ formatTime(event.failed_at) }} with {{ event.failed_with }}
            </p>
            <p class="text-small text-soft">{{ event.id }}</p>
          </li>
        </ul>
      </li>
    </ul>
    <slot />
    <p v-if="unexplained > 0" class="mt-5 max-w-[38em]">
      The server stopped before it could write down why {{ unexplained }} more failed. The logs show
      it.
    </p>
  </section>
</template>
