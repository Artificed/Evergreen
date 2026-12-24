<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { demoQuery, operatorQuery } from "@/api/queries";
import { demoVisit } from "@/api/visit";
import { withChat } from "@/assistant/chat";
import { formatTimeLeft } from "@/lib/format";
import { useNow } from "@/lib/use-now";
import LogOut from "@/operator/log-out.vue";

const ACCOUNT = { name: "Your account", to: "/account" };
const OPERATOR = { name: "Operator page", to: "/operator" };

const route = useRoute();
const now = useNow();

const isStart = computed(() => route.path === "/");
const isOperatorPage = computed(() => route.path.startsWith(OPERATOR.to));
const pages = computed(() => (isStart.value ? [OPERATOR] : [ACCOUNT, OPERATOR]));

const { data: isSignedIn } = useQuery({ ...demoQuery, enabled: false });
const { data: isOperator } = useQuery({ ...operatorQuery, enabled: () => isOperatorPage.value });
const isLoggedIn = computed(() => isOperatorPage.value && isOperator.value === true);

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
      <div
        :class="{ 'max-sm:order-1 max-sm:basis-full': !isStart }"
        class="flex flex-wrap gap-x-5.5 sm:gap-x-7.5"
      >
        <RouterLink
          v-for="{ name, to } in pages"
          :key="to"
          :aria-current="placeOf(to)"
          :to="withChat(to)"
          class="nav-item"
        >
          {{ name }}
        </RouterLink>
        <a
          v-if="isStart"
          class="nav-item max-sm:hidden"
          href="https://github.com/Artificed/Evergreen"
        >
          Code on GitHub
        </a>
        <LogOut v-else-if="isLoggedIn" />
      </div>
      <span v-if="demoEnds && !isStart && !isLoggedIn" class="text-soft max-sm:text-small">
        Demo ends in {{ demoEnds }}
      </span>
    </nav>
  </header>
</template>
