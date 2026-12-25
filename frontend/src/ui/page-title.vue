<script setup lang="ts">
import { useTemplateRef } from "vue";
import type { Summary } from "@/account/account-state";
import { useFocusOnNavigation } from "@/lib/use-focus-on-navigation";
import { useTabTitle } from "@/lib/use-tab-title";

const { tab, text, title, tone } = defineProps<Summary & { tab: string }>();

useFocusOnNavigation(useTemplateRef<HTMLHeadingElement>("heading"));
useTabTitle(() => `${tab} - Evergreen`);
</script>

<template>
  <div class="pt-[clamp(2.25rem,5vw,3.75rem)] pb-7">
    <div aria-live="polite">
      <h1
        ref="heading"
        class="max-w-[17em] text-title"
        :class="{ 'text-alarm': tone === 'bad' }"
        tabindex="-1"
      >
        {{ title }}
      </h1>
      <p v-if="text" class="mt-3.5 max-w-[38em] text-lead text-pretty">{{ text }}</p>
    </div>
    <div class="mt-5.5 flex flex-wrap items-start gap-3 empty:hidden"><slot /></div>
  </div>
</template>
