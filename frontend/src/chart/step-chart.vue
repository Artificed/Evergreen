<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from "vue";
import ChartDrawing from "@/chart/chart-drawing.vue";
import ChartMarks from "@/chart/chart-marks.vue";
import { type Days, describeDay, describeStretch, nameOf } from "@/chart/days";
import { HEIGHT, LEVELS, layOutChart, scaleFor, scaleToFit, topOf } from "@/chart/lay-out";
import { widthOf } from "@/chart/text-width";
import { useDrag } from "@/chart/use-drag";
import { useRoom } from "@/chart/use-room";
import { useShownDay } from "@/chart/use-shown-day";

type Props = {
  caption?: string;
  days: Days;
  label?: string;
  linked?: boolean;
  movingTo?: number | null;
  begins?: number;
  fit?: boolean;
};

const {
  begins,
  caption = "The dashed line is what comes next if nothing changes.",
  days,
  fit,
  label,
  linked,
  movingTo = null,
} = defineProps<Props>();

const scroller = useTemplateRef<HTMLElement>("scroller");
const room = useRoom(scroller);
const shown = useShownDay(() => ({ begins: begins ?? days.today, movingTo, today: days.today }));
const drag = useDrag(scroller);
const pointer = ref<number | null>(null);

const scale = computed(() => (fit ? scaleToFit(room.value, days) : scaleFor(room.value)));
const chart = computed(() =>
  layOutChart(days, { ...scale.value, day: shown.value, room: room.value, widthOf }),
);

const pointedDay = computed(() => {
  if (pointer.value === null) {
    return null;
  }
  const day = days.first + Math.floor(pointer.value / scale.value.dayWidth);
  return describeDay(Math.max(days.first, Math.min(day, days.last)), days);
});

function point({ clientX, currentTarget, pointerType }: PointerEvent) {
  if (pointerType !== "touch" && currentTarget instanceof HTMLElement) {
    pointer.value = Math.round(clientX - currentTarget.getBoundingClientRect().left);
  }
}

watch(
  [() => chart.value.left, room],
  ([left]) => {
    if (scroller.value) {
      scroller.value.scrollLeft = left;
    }
  },
  { flush: "post" },
);
</script>

<template>
  <figure>
    <figcaption class="relative mb-1 min-h-6.5 text-small text-soft">
      <span :class="{ invisible: pointedDay }">{{ caption }}</span>
      <span v-if="pointedDay" class="absolute inset-x-0 bottom-0.5">{{ pointedDay }}</span>
    </figcaption>
    <div class="grid grid-cols-[4.6rem_minmax(0,1fr)]">
      <div aria-hidden="true" class="relative">
        <span
          v-for="level in LEVELS"
          :key="level"
          :style="{ top: `${topOf(level)}px` }"
          class="absolute -translate-y-1/2 whitespace-nowrap text-[14px] text-soft"
        >
          {{ nameOf(level) }}
        </span>
      </div>
      <div :class="{ faded: !fit }" class="relative isolate">
        <!-- biome-ignore lint/a11y/useKeyWithClickEvents: it only stops the click at the end of a drag -->
        <section
          ref="scroller"
          :aria-label="fit ? undefined : label"
          :class="{ scroller: !fit }"
          :tabindex="fit ? undefined : 0"
          class="overflow-hidden"
          @click.capture="drag.end"
          @dragstart.prevent
          @pointerdown="drag.begin"
          @pointermove="drag.pull"
        >
          <div
            :style="{ height: `${HEIGHT}px`, width: `${chart.width}px` }"
            class="relative"
            @pointerleave="pointer = null"
            @pointermove="point"
          >
            <ChartDrawing :chart="chart" :pointer="pointer" />
            <ChartMarks :linked="linked" :marks="chart.marks" />
            <ol class="sr-only">
              <li v-for="stretch in days.stretches" :key="stretch.from">
                {{ describeStretch(stretch, days) }}
              </li>
            </ol>
          </div>
        </section>
      </div>
    </div>
  </figure>
</template>

<style scoped>
.scroller {
  overflow-x: auto;
  overscroll-behavior-x: contain;
  cursor: grab;
  user-select: none;

  &:active {
    cursor: grabbing;
  }

  &::-webkit-scrollbar {
    height: 0.375rem;
  }

  &::-webkit-scrollbar-thumb {
    border-radius: 0.1875rem;
    background: var(--color-soft);
  }

  @supports not selector(::-webkit-scrollbar) {
    scrollbar-color: var(--color-soft) transparent;
    scrollbar-width: thin;
  }
}

.faded::before {
  content: "";
  position: absolute;
  inset: 0 auto 0.5rem 0;
  z-index: 1;
  width: 1.75rem;
  background: linear-gradient(to right, var(--color-paper), transparent);
  pointer-events: none;
}
</style>
