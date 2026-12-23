<script setup lang="ts">
import { useTemplateRef } from "vue";
import { useRouter } from "vue-router";
import { useAccount } from "@/account/account-context";
import PortalButton from "@/account/portal-button.vue";
import { useArrival } from "@/lib/use-arrival";
import PlanList from "@/plans/plan-list.vue";

const account = useAccount();
const router = useRouter();

useArrival(useTemplateRef<HTMLHeadingElement>("heading"));

function goBack(news: string) {
  account.waitFor(news);
  router.push("/account");
}
</script>

<template>
  <div class="max-w-4xl">
    <h2 ref="heading" class="text-section" tabindex="-1">Change plan</h2>
    <p v-if="account.me.ends_at" class="mt-3">
      Your plan is set to end. Keep it first, then you can change it.
    </p>
    <p v-if="account.me.banner" class="mt-3">
      Fix your card first. After the payment you can change your plan.
    </p>
    <PlanList :me="account.me" class="mt-4" @news="goBack" />
    <section v-if="account.me.plan !== 'free'" class="mt-12">
      <h2 class="text-section">Your card</h2>
      <p class="mt-3 mb-5 max-w-[34em]">
        Stripe keeps your card, so you change it on Stripe's page.
      </p>
      <PortalButton look="plain">Update your card</PortalButton>
    </section>
  </div>
</template>
