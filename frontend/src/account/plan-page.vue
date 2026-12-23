<script setup lang="ts">
import { useRouter } from "vue-router";
import { useAccount } from "@/account/account-context";
import PortalButton from "@/account/portal-button.vue";
import PlanList from "@/plans/plan-list.vue";

const account = useAccount();
const router = useRouter();

function goBack(news: string) {
  account.waitFor(news);
  router.push("/account");
}
</script>

<template>
  <div class="max-w-4xl pt-2">
    <h2 class="sr-only">Plans</h2>
    <PlanList :me="account.me" @news="goBack" />
    <section v-if="account.me.plan !== 'free'" class="mt-12">
      <h2 class="text-section">Your card</h2>
      <p class="mt-3 mb-5 max-w-[34em]">
        Stripe keeps your card, so you change it on Stripe's page.
      </p>
      <PortalButton look="plain">Update your card</PortalButton>
    </section>
  </div>
</template>
