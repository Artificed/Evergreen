<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { demoQuery } from "@/api/queries";
import { demoVisit } from "@/api/visit";
import { formatTimeLeft } from "@/lib/format";
import { useNow } from "@/lib/use-now";
import { CODE } from "@/ui/site-links";

const ACCOUNT = "/account";

const route = useRoute();
const now = useNow();

const isStart = computed(() => route.path === "/");

const { data: isSignedIn } = useQuery({ ...demoQuery, enabled: false });

const demoEnds = computed(() => {
  const ends = isSignedIn.value === false ? null : demoVisit.ends();
  return ends && formatTimeLeft(ends, now.value);
});

function placeOf(address: string) {
  if (route.path === address) {
    return "page";
  }
  return route.path.startsWith(`${address}/`) ? "true" : undefined;
}
</script>

<template>
  <header class="border-b border-ink">
    <nav
      aria-label="Evergreen"
      class="page-width flex flex-wrap items-baseline gap-x-5.5 gap-y-1 py-4.5 sm:gap-x-7.5"
    >
      <RouterLink class="mr-auto text-name font-semibold no-underline hover:underline" to="/">
        Evergreen
      </RouterLink>
      <a v-if="isStart" :href="CODE" class="nav-item">Code on GitHub</a>
      <div v-else class="max-sm:order-1 max-sm:basis-full">
        <RouterLink :aria-current="placeOf(ACCOUNT)" :to="ACCOUNT" class="nav-item">
          Your account
        </RouterLink>
      </div>
      <span v-if="demoEnds && !isStart" class="text-soft max-sm:text-small">
        Demo ends in {{ demoEnds }}
      </span>
    </nav>
  </header>
</template>
