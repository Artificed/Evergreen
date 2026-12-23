<script setup lang="ts">
import { type Mark, toDate } from "@/chart/days";
import { labelOf, type PlacedMark } from "@/chart/lay-out";
import { formatDay } from "@/lib/format";

const { linked, marks } = defineProps<{ linked: boolean; marks: readonly PlacedMark[] }>();

const placeOf = ({ at, label, line }: PlacedMark) => ({
  left: `${label?.left ?? at - 12}px`,
  top: `${label?.top ?? line - 12}px`,
});

const addressOf = ({ day, planned }: Mark) => (linked && !planned ? `#day-${day}` : undefined);

const tell = ({ day, label, more }: Mark) =>
  `${formatDay(toDate(day))}: ${label}${more > 0 ? ` and ${more} more` : ""}`;
</script>

<template>
  <ol>
    <li v-for="placed in marks" :key="placed.mark.day">
      <a
        :class="{ late: placed.mark.tone === 'bad' }"
        :href="addressOf(placed.mark)"
        :style="placeOf(placed)"
      >
        <span class="sr-only">{{ tell(placed.mark) }}</span>
        <span v-if="placed.label" aria-hidden="true">{{ labelOf(placed.mark) }}</span>
      </a>
    </li>
  </ol>
</template>

<style scoped>
a {
  --halo: var(--color-paper);
  position: absolute;
  min-width: 24px;
  height: 24px;
  font-size: 14px;
  line-height: 24px;
  text-decoration: none;
  text-shadow:
    2px 0 var(--halo),
    -2px 0 var(--halo),
    0 2px var(--halo),
    0 -2px var(--halo),
    2px 2px var(--halo),
    -2px 2px var(--halo),
    2px -2px var(--halo),
    -2px -2px var(--halo);
  white-space: nowrap;

  &.late {
    color: var(--color-alarm);
    font-weight: 600;
  }

  &:any-link:hover {
    text-decoration: underline 1px;
  }
}
</style>
