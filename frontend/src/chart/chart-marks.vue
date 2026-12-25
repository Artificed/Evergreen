<script setup lang="ts">
import { type Mark, toDate } from "@/chart/days";
import type { PlacedMark } from "@/chart/lay-out";
import { formatDay } from "@/lib/format";

const { linked, marks } = defineProps<{ linked: boolean; marks: readonly PlacedMark[] }>();

const positionOf = ({ at, label, line }: PlacedMark) => ({
  left: `${label?.left ?? at - 12}px`,
  top: `${label?.top ?? line - 12}px`,
});

const addressOf = ({ day, planned }: Mark) => (linked && !planned ? `#day-${day}` : undefined);

const markLabel = ({ day, label, more }: Mark) =>
  `${formatDay(toDate(day))}: ${label}${more > 0 ? ` and ${more} more` : ""}`;
</script>

<template>
  <ol>
    <li v-for="placed in marks" :key="placed.mark.day">
      <a
        :class="{ late: placed.mark.tone === 'bad' }"
        :href="addressOf(placed.mark)"
        :style="positionOf(placed)"
      >
        <span class="sr-only">{{ markLabel(placed.mark) }}</span>
        <span v-if="placed.label" aria-hidden="true" class="name">{{ placed.mark.label }}</span>
      </a>
    </li>
  </ol>
</template>

<style scoped>
a {
  position: absolute;
  min-width: 24px;
  height: 24px;
  font-size: 14px;
  line-height: 24px;
  text-decoration: none;
  white-space: nowrap;

  &.late {
    color: var(--color-alarm);
    font-weight: 600;
  }

  &:any-link:hover {
    text-decoration: underline 1px;
  }
}

.name {
  margin-inline: -3px;
  padding-inline: 3px;
  background: var(--color-paper);
}
</style>
