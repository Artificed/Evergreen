<script setup lang="ts">
import { type Bar, describeBar, describeBars } from "@/health/describe-health";
import { formatDay } from "@/lib/format";

const { bars } = defineProps<{ bars: readonly Bar[] }>();

const LOOKS: Readonly<Record<Bar["state"], string>> = {
  empty: "h-6 border-soft",
  kept: "h-6 border-ink bg-ink",
  missed: "h-9 border-alarm bg-alarm",
};
</script>

<template>
  <figure>
    <div :aria-label="describeBars(bars)" class="flex h-9 items-end gap-0.75" role="img">
      <span
        v-for="bar in bars"
        :key="bar.day"
        :class="LOOKS[bar.state]"
        :title="describeBar(bar)"
        class="flex-1 border hover:opacity-60"
      />
    </div>
    <figcaption class="mt-1.5 flex justify-between text-small text-soft">
      <span v-for="bar in [bars[0], bars.at(-1)]" :key="bar?.day">
        {{ bar && formatDay(bar.day) }}
      </span>
    </figcaption>
  </figure>
</template>
