<script setup lang="ts">
import { useInfiniteQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { RouterLink } from "vue-router";
import CustomerList from "@/operator/customer-list.vue";
import { countStuck, describeStuck, type Stuck } from "@/operator/describe-events";
import LoginButton from "@/operator/login-button.vue";
import { failedEventsQuery } from "@/operator/queries";
import RequestList from "@/operator/request-list.vue";
import StuckEvents from "@/operator/stuck-events.vue";
import { buttonStyle } from "@/ui/button-style";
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
const isVisitor = computed(() => stuck.value.queue === null);
</script>

<template>
  <LoadedPage :names="names" :query="failedEvents">
    <main class="page-width pb-24">
      <PageTitle v-bind="describeStuck(stuck)" tab="Operator page">
        <RouterLink :class="buttonStyle({ look: 'plain' })" to="/operator/health">
          Health of the site
        </RouterLink>
      </PageTitle>
      <div class="grid max-w-4xl gap-14 pt-4">
        <StuckEvents v-if="countStuck(stuck) > 0" :stuck="stuck">
          <ShowMore :query="failedEvents" />
        </StuckEvents>
        <RequestList :only-me="isVisitor" />
        <CustomerList :only-me="isVisitor" />
        <template v-if="isVisitor">
          <section v-if="countStuck(stuck) === 0">
            <h2 class="text-section">Stuck events</h2>
            <p class="mt-3 max-w-[38em]">
              An event from Stripe that fails three times stops here until an operator sends it
              back. None of yours is stuck.
            </p>
          </section>
          <section>
            <p class="mb-4 max-w-[38em]">
              Do you run this site? Then log in to see every customer and send stuck events back.
            </p>
            <LoginButton look="plain">Log in as an operator</LoginButton>
          </section>
        </template>
      </div>
    </main>
  </LoadedPage>
</template>
