<script setup lang="ts">
import { useInfiniteQuery } from "@tanstack/vue-query";
import { computed, ref, useTemplateRef } from "vue";
import { moveTo } from "@/lib/move-to";
import { requestsQuery } from "@/operator/queries";
import WaitingRequest from "@/operator/waiting-request.vue";
import LoadedSection from "@/ui/loaded-section.vue";
import ShowMore from "@/ui/show-more.vue";

const { onlyMe } = defineProps<{ onlyMe: boolean }>();

const heading = useTemplateRef<HTMLHeadingElement>("heading");
const news = ref<string | null>(null);

const { state: found } = useInfiniteQuery(requestsQuery);
const requests = computed(() => found.data?.pages.flatMap(({ items }) => items) ?? []);

function finish(text: string) {
  news.value = text;
  moveTo(heading.value);
}
</script>

<template>
  <section>
    <h2 ref="heading" class="scroll-mt-6 text-section" tabindex="-1">Requests</h2>
    <p class="mt-3 max-w-[38em]">
      The assistant can only ask for a refund, and a person decides about it here. Questions that
      customers send to a person show up here too.
    </p>
    <p class="font-semibold not-empty:mt-4" role="status">
      <template v-if="news">{{ news }}</template>
    </p>
    <LoadedSection :query="found" height="mt-6 h-28">
      <p v-if="requests.length === 0" class="mt-3">
        {{ onlyMe ? "None of yours is waiting right now." : "Nobody is waiting right now." }}
      </p>
      <ul v-else class="mt-6">
        <li
          v-for="request in requests"
          :key="request.question.id"
          class="border-t border-ink pt-4 pb-6"
        >
          <WaitingRequest :only-me="onlyMe" :request="request" @done="finish" />
        </li>
      </ul>
    </LoadedSection>
    <ShowMore :query="found" />
  </section>
</template>
