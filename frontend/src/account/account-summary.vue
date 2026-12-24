<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { describeAccount, describePlanPage } from "@/account/describe-account";
import KeepButton from "@/account/keep-button.vue";
import PortalButton from "@/account/portal-button.vue";
import type { Me } from "@/api/queries";
import { withChat } from "@/assistant/chat";
import { planOf } from "@/plans/plans";
import { buttonStyle } from "@/ui/button-style";
import PageTitle from "@/ui/page-title.vue";

const { me, news } = defineProps<{ me: Me; news: string | null }>();
const emit = defineEmits<{ news: [text: string] }>();

const route = useRoute();
const isPlanPage = computed(() => route.name === "plan");
const summary = computed(() => (isPlanPage.value ? describePlanPage(me) : describeAccount(me)));
</script>

<template>
  <PageTitle
    :key="String(route.name)"
    :tab="isPlanPage ? 'Change plan' : 'Your account'"
    :text="news ?? summary.text"
    :title="summary.title"
    :tone="summary.tone"
  >
    <PortalButton v-if="me.banner">Fix your card</PortalButton>
    <KeepButton v-if="me.ends_at" :name="planOf(me.plan).name" @news="emit('news', $event)" />
    <RouterLink
      v-if="isPlanPage"
      :class="buttonStyle({ look: 'plain' })"
      :to="withChat('/account')"
    >
      Back to your account
    </RouterLink>
    <a v-else-if="me.plan === 'free'" :class="buttonStyle()" href="#plans">Pick a plan</a>
    <RouterLink
      v-else-if="!me.banner"
      :class="buttonStyle({ look: 'plain' })"
      :to="withChat('/account/plan')"
    >
      Change plan
    </RouterLink>
  </PageTitle>
</template>
