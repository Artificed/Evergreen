<script setup lang="ts">
import { useRouter } from "vue-router";
import { useAccount } from "@/account/account-context";
import PortalButton from "@/account/portal-button.vue";
import { withChat } from "@/assistant/chat";
import PlanList from "@/plans/plan-list.vue";

const account = useAccount();
const router = useRouter();

function goBack(news: string) {
  account.waitFor(news);
  router.push(withChat("/account"));
}
</script>

<template>
  <div class="max-w-4xl pt-2">
    <h2 class="sr-only">Plans</h2>
    <PlanList :me="account.me" @news="goBack" />
    <section v-if="account.me.plan !== 'free'" class="mt-12">
      <h2 class="text-section">Your card</h2>
      <div class="mt-4"><PortalButton look="plain">Update your card</PortalButton></div>
    </section>
  </div>
</template>
