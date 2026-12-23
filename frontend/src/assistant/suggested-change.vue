<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useAccount } from "@/account/account-context";
import { stateOf } from "@/account/account-state";
import { usePreview } from "@/api/queries";
import type { Suggestion } from "@/assistant/queries";
import ChangePanel from "@/plans/change-panel.vue";
import { nameWithSeats } from "@/plans/plans";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { isNewest, suggestion } = defineProps<{ suggestion: Suggestion; isNewest: boolean }>();

const account = useAccount();
const preview = usePreview();
const wasPressed = ref(false);

const isCurrent = computed(
  () => account.me.plan === suggestion.plan && account.me.seats === suggestion.seats,
);
const mayChange = computed(() => ["active", "trial"].includes(stateOf(account.me).kind));

function check() {
  wasPressed.value = true;
  preview.start(suggestion);
}

onMounted(() => {
  if (isNewest && mayChange.value && !isCurrent.value) {
    preview.start(suggestion);
  }
});
</script>

<template>
  <p v-if="isCurrent" class="font-semibold">
    That's your plan now: {{ nameWithSeats(suggestion.plan, suggestion.seats) }}.
  </p>
  <div v-else-if="mayChange">
    <ChangePanel
      v-if="preview.data"
      v-slot="{ hasFailed }"
      :preview="preview.data"
      :takes-focus="wasPressed"
      @news="account.waitFor"
    >
      <ActionButton v-if="hasFailed" look="plain" @click="check">
        Check the price again
      </ActionButton>
    </ChangePanel>
    <ActionButton
      v-else
      :busy="preview.isPending"
      look="plain"
      size="small"
      waiting="Checking the price…"
      @click="check"
    >
      See what you'd pay today
    </ActionButton>
    <ErrorText :error="preview.error" />
  </div>
</template>
