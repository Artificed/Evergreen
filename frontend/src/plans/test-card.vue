<script setup lang="ts">
import { ref } from "vue";
import ActionButton from "@/ui/action-button.vue";

const CARD = "4242 4242 4242 4242";

const label = ref("Copy card number");

async function copy() {
  try {
    await navigator.clipboard.writeText(CARD.replaceAll(" ", ""));
    label.value = "Copied";
  } catch {
    label.value = "Copying isn't allowed";
  }
}
</script>

<template>
  <div class="flex w-fit flex-wrap items-center gap-x-6 gap-y-3 rounded-panel bg-wash px-5 py-4">
    <p class="max-w-[30em]">
      Stripe asks for a card on its own page. Use the test card
      <strong class="numbers font-semibold whitespace-nowrap">{{ CARD }}</strong>, any later date
      and any three digits.
    </p>
    <ActionButton look="plain" size="small" @click="copy">
      <span aria-live="polite">{{ label }}</span>
    </ActionButton>
  </div>
</template>
