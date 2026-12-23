<script setup lang="ts">
const MOST_SEATS = 500;

const { step } = defineProps<{ step: number }>();
const seats = defineModel<number>({ required: true });

const allowed = (value: number) => Math.max(step, Math.min(Math.round(value) || step, MOST_SEATS));

function type({ target }: Event) {
  const { valueAsNumber } = target as HTMLInputElement;
  if (valueAsNumber === allowed(valueAsNumber)) {
    seats.value = valueAsNumber;
  }
}

function finish({ target }: Event) {
  const input = target as HTMLInputElement;
  input.valueAsNumber = allowed(input.valueAsNumber);
  seats.value = input.valueAsNumber;
}
</script>

<template>
  <div class="inline-flex items-stretch rounded-button border border-ink">
    <button
      :aria-disabled="seats <= step || undefined"
      aria-label="Fewer seats"
      type="button"
      @click="seats = allowed((Math.ceil(seats / step) - 1) * step)"
    >
      −
    </button>
    <input
      :max="MOST_SEATS"
      :min="step"
      :step="step"
      :value="seats"
      aria-label="Seats"
      class="numbers w-[3.2ch] text-right font-semibold"
      type="number"
      @change="finish"
      @input="type"
    >
    <span aria-hidden="true" class="self-center pl-1.5">seats</span>
    <button
      :aria-disabled="seats >= MOST_SEATS || undefined"
      aria-label="More seats"
      type="button"
      @click="seats = allowed((Math.floor(seats / step) + 1) * step)"
    >
      +
    </button>
  </div>
</template>

<style scoped>
button {
  width: 2.75rem;
  min-height: 2.625rem;
  border-radius: var(--radius-button);
  font-size: var(--text-lead);
  cursor: pointer;

  &:hover {
    background: var(--color-wash);
  }

  &[aria-disabled] {
    color: var(--color-soft);
    cursor: default;
  }
}

input {
  appearance: textfield;

  &::-webkit-inner-spin-button {
    appearance: none;
  }
}
</style>
