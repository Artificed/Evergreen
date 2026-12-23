<script setup lang="ts">
import { computed, useId } from "vue";
import { BOTTOM, type Chart, FLAG, HEIGHT, LEVELS, topOf } from "@/chart/lay-out";

const { chart } = defineProps<{ chart: Chart; pointer: number | null }>();
const id = useId();

const leads = computed(() =>
  chart.marks.flatMap(({ at, label, line }) =>
    label && label.bottom < line - 8 ? [{ at, line, bottom: label.bottom - 3 }] : [],
  ),
);
</script>

<template>
  <svg
    :height="HEIGHT"
    :viewBox="`0 0 ${chart.width} ${HEIGHT}`"
    :width="chart.width"
    aria-hidden="true"
  >
    <defs>
      <clipPath :id="`${id}-past`">
        <rect :height="HEIGHT" :width="Math.max(0, chart.today)" x="0" y="0" />
      </clipPath>
      <clipPath :id="`${id}-ahead`">
        <rect
          :height="HEIGHT"
          :width="Math.max(0, chart.width - chart.today)"
          :x="chart.today"
          y="0"
        />
      </clipPath>
    </defs>
    <g :clip-path="`url(#${id}-past)`">
      <path
        v-for="{ area, from, late } in chart.lines"
        :key="from"
        :class="{ late }"
        :d="area"
        class="area"
      />
    </g>
    <path
      v-for="level in LEVELS"
      :key="level"
      :d="`M0 ${topOf(level)}H${chart.width}`"
      class="level"
    />
    <path :d="`M0 ${BOTTOM}H${chart.width}`" class="axis" />
    <template v-for="{ at, text } in chart.ticks" :key="at">
      <path :d="`M${at} ${BOTTOM}v5`" class="axis" />
      <text v-if="text" :x="at" :y="BOTTOM + 22">{{ text }}</text>
    </template>
    <path
      v-for="{ at, bottom, line } in leads"
      :key="at"
      :d="`M${at} ${line}V${bottom}`"
      class="pointer"
    />
    <g :clip-path="`url(#${id}-ahead)`" class="ahead">
      <path
        v-for="{ from, late, path } in chart.lines"
        :key="from"
        :class="{ late }"
        :d="path"
        class="line"
      />
    </g>
    <g :clip-path="`url(#${id}-past)`">
      <path
        v-for="{ from, late, path } in chart.lines"
        :key="from"
        :class="{ late }"
        :d="path"
        class="line"
      />
    </g>
    <text v-for="{ bottom, left, text } in chart.notes" :key="left" :x="left" :y="bottom - 4">
      {{ text }}
    </text>
    <path :d="`M${chart.today} 4V${BOTTOM}`" class="axis" />
    <path v-if="pointer !== null" :d="`M${pointer} 4V${BOTTOM}`" class="pointer" />
    <circle
      v-for="{ at, line, mark } in chart.marks"
      :key="mark.day"
      :class="{ late: mark.tone === 'bad', planned: mark.planned }"
      :cx="at"
      :cy="line"
      class="dot"
      r="5.5"
    />
    <rect
      :height="FLAG.height"
      :width="FLAG.width"
      :x="chart.flag.at - FLAG.width / 2"
      :y="BOTTOM"
      class="flag"
      rx="3"
    />
    <text :x="chart.flag.at" :y="BOTTOM + 17.5" class="date">{{ chart.flag.text }}</text>
  </svg>
</template>

<style scoped>
svg {
  display: block;
  font-size: 14px;
  font-variant-numeric: lining-nums tabular-nums;
}

text {
  fill: var(--color-soft);
}

.area {
  fill: var(--color-wash);
  shape-rendering: crispedges;

  &.late {
    fill: var(--color-alarm-wash);
  }
}

.level,
.axis,
.pointer {
  stroke: var(--color-rule);
  shape-rendering: crispedges;
}

.axis {
  stroke: var(--color-ink);
}

.pointer {
  stroke: var(--color-soft);
}

.line {
  fill: none;
  stroke: var(--color-ink);
  stroke-width: 2.5;
  stroke-linejoin: round;

  .ahead & {
    stroke-width: 1.5;
    stroke-dasharray: 5 4;
  }

  &.late {
    stroke: var(--color-alarm);
  }
}

.dot {
  fill: var(--color-ink);
  stroke: var(--color-paper);
  stroke-width: 2;

  &.late {
    fill: var(--color-alarm);
  }

  &.planned {
    fill: var(--color-paper);
    stroke: var(--color-ink);
    stroke-width: 1.5;
  }

  &.planned.late {
    stroke: var(--color-alarm);
  }
}

.flag {
  fill: var(--color-ink);
}

.date {
  fill: var(--color-paper);
  font-weight: 600;
  text-anchor: middle;
}
</style>
