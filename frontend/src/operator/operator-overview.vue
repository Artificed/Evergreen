<script setup lang="ts">
import { useInfiniteQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import CustomerList from "@/operator/customer-list.vue";
import { countStuck, describeStuck, type Stuck } from "@/operator/describe-events";
import LoginButton from "@/operator/login-button.vue";
import { failedEventsQuery } from "@/operator/queries";
import StuckEvents from "@/operator/stuck-events.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import type { PageNames } from "@/ui/page-names";
import PageTitle from "@/ui/page-title.vue";
import ShowMore from "@/ui/show-more.vue";

const { names } = defineProps<{ names: PageNames }>();

const { state: failedEvents } = useInfiniteQuery(failedEventsQuery);

const stuck = computed((): Stuck => {
  const pages = failedEvents.data?.pages ?? [];
  return {
    events: pages.flatMap(({ items }) => items),
    more: failedEvents.hasNextPage,
    queue: pages[0]?.queue ?? null,
  };
});
</script>

<template>
  <LoadedPage :names="names" :query="failedEvents">
    <main class="page-width pb-24">
      <PageTitle v-bind="describeStuck(stuck)" tab="Operator page" />
      <div class="grid max-w-4xl gap-14 pt-4">
        <StuckEvents v-if="countStuck(stuck) > 0" :stuck="stuck">
          <ShowMore :query="failedEvents" />
        </StuckEvents>
        <CustomerList :only-me="stuck.queue === null" />
        <section v-if="stuck.queue === null">
          <p class="mb-4 max-w-[36em]">
            An operator sees the accounts of all visitors and can send stuck events back.
          </p>
          <LoginButton look="plain">Log in as an operator</LoginButton>
        </section>
      </div>
    </main>
  </LoadedPage>
</template>
