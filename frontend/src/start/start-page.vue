<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed, useTemplateRef } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { demoQuery } from "@/api/queries";
import { withChat } from "@/assistant/chat";
import StepChart from "@/chart/step-chart.vue";
import { useArrival } from "@/lib/use-arrival";
import { useMedia } from "@/lib/use-media";
import { useTabTitle } from "@/lib/use-tab-title";
import { EXAMPLE, EXAMPLE_BEGINS } from "@/start/example";
import TryButton from "@/start/try-button.vue";
import { buttonStyle } from "@/ui/button-style";

const CARDS = [
  {
    title: "Skip ahead",
    text: "Skip to the next payment and see what gets charged, or cancel and skip to the day your plan ends.",
  },
  {
    title: "Make a payment fail",
    text: "See what happens in the next seven days.",
  },
  {
    title: "Try to break it",
    text: "Send an event again, shuffle the events of the last month, or crash the server in the middle of one.",
  },
  {
    title: "Ask about your bill",
    text: "An AI assistant answers from your invoices and can ask for a refund.",
  },
];

const router = useRouter();
const { data: isSignedIn } = useQuery(demoQuery);
const isTouch = useMedia("(pointer: coarse)");
const caption = computed(() =>
  isTouch.value
    ? "An example of a subscription, day by day"
    : "An example of a subscription. Point at a day to see its plan.",
);

useArrival(useTemplateRef<HTMLHeadingElement>("heading"));
useTabTitle(() => "Evergreen, a subscription you can fast forward");
</script>

<template>
  <main class="page-width pb-24">
    <div class="pt-[clamp(2.75rem,6vw,4.75rem)] pb-[clamp(2rem,4vw,3rem)]">
      <h1 ref="heading" class="text-hero" tabindex="-1">A subscription you can fast forward</h1>
      <p class="mt-5 max-w-[36em] text-lead">
        Evergreen does the billing for a small app with monthly plans. Pick a plan, skip ahead, and
        see what happens to the payments and to your account.
      </p>
      <div class="mt-7.5 flex flex-wrap items-center gap-x-6.5 gap-y-4">
        <RouterLink
          v-if="isSignedIn"
          :class="buttonStyle({ size: 'large' })"
          :to="withChat('/account')"
        >
          Back to your demo
        </RouterLink>
        <TryButton v-else @started="router.push('/account')">Try the demo</TryButton>
        <p class="max-w-[24em] text-small text-soft">
          It works without a sign-up or real money, and your account gets deleted after 24 hours.
        </p>
      </div>
    </div>
    <StepChart :begins="EXAMPLE_BEGINS" :caption="caption" :days="EXAMPLE" fit />
    <section class="pt-[clamp(2.75rem,5vw,4.25rem)]">
      <h2 class="text-section">What to do in the demo</h2>
      <ul class="mt-6.5 grid gap-x-10 gap-y-9 sm:grid-cols-2 xl:grid-cols-4">
        <li v-for="{ text, title } in CARDS" :key="title" class="border-t border-ink pt-4">
          <h3 class="text-lead">{{ title }}</h3>
          <p class="mt-1.5">{{ text }}</p>
        </li>
      </ul>
      <p class="mt-14 max-w-[41em]">
        Your account lists the events from Stripe and what each one changed.
        <a href="https://github.com/Artificed/Evergreen">See how it's built</a>
      </p>
    </section>
  </main>
</template>
