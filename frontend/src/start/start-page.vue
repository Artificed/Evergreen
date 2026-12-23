<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { useTemplateRef } from "vue";
import { RouterLink } from "vue-router";
import { demoQuery } from "@/api/queries";
import StepChart from "@/chart/step-chart.vue";
import { useArrival } from "@/lib/use-arrival";
import { useTabTitle } from "@/lib/use-tab-title";
import { EXAMPLE, EXAMPLE_BEGINS } from "@/start/example";
import TryButton from "@/start/try-button.vue";
import { buttonStyle } from "@/ui/button-style";
import { CODE } from "@/ui/site-links";

const STEPS = [
  {
    title: "1. Start a plan",
    text: "You pay on Stripe's own page with a test card, and your account follows a moment later.",
  },
  {
    title: "2. Skip ahead",
    text: "Skip a day, a week or a whole month. Trials end, payments come in and plans renew while you watch.",
  },
  {
    title: "3. Make it go wrong",
    text: "Let a payment fail and see the reminders, the seven days to fix it, and what happens after them.",
  },
  {
    title: "4. Ask about your bill",
    text: "An AI assistant answers from your own invoices. It can ask for a refund, but only a person can approve one.",
  },
];

const { data: isSignedIn } = useQuery(demoQuery);

useArrival(useTemplateRef<HTMLHeadingElement>("heading"));
useTabTitle(() => "Evergreen, a subscription you can fast forward");
</script>

<template>
  <main class="page-width pb-24">
    <div class="pt-[clamp(2.75rem,6vw,4.75rem)] pb-[clamp(2rem,4vw,3rem)]">
      <h1 ref="heading" class="text-hero" tabindex="-1">A subscription you can fast forward</h1>
      <p class="mt-5 max-w-[36em] text-intro">
        Evergreen does the billing for a small app with monthly plans. Pick a plan, skip ahead, and
        see what happens to the payments and to your account.
      </p>
      <div class="mt-7.5 flex flex-wrap items-center gap-x-6.5 gap-y-4">
        <RouterLink v-if="isSignedIn" :class="buttonStyle({ size: 'large' })" to="/account">
          Back to your demo
        </RouterLink>
        <TryButton v-else>Try the demo</TryButton>
        <p class="max-w-[24em] text-small text-soft">
          No sign-up and no real money. Your account is private and gets deleted after 24 hours.
        </p>
      </div>
    </div>
    <StepChart
      :begins="EXAMPLE_BEGINS"
      :days="EXAMPLE"
      caption="An example of a subscription, day by day"
      fit
    />
    <section class="pt-[clamp(2.75rem,5vw,4.25rem)]">
      <h2 class="text-section">What to do in the demo</h2>
      <ol class="mt-6.5 grid gap-x-14 gap-y-9 md:grid-cols-2">
        <li v-for="{ text, title } in STEPS" :key="title" class="border-t border-ink pt-4">
          <h3 class="text-lead">{{ title }}</h3>
          <p class="mt-1.5">{{ text }}</p>
        </li>
      </ol>
      <p class="mt-14 max-w-[41em]">
        Behind the page, Stripe sends events that can arrive twice or in the wrong order. Your
        account shows each one, what Evergreen decided, and what changed.
        <a :href="CODE">See how it's built</a>
      </p>
    </section>
  </main>
</template>
