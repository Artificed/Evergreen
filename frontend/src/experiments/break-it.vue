<script setup lang="ts">
import { computed, useId } from "vue";
import { type ExperimentKind, isRunning, type Me, useExperiment } from "@/api/queries";
import { describeExperiment } from "@/experiments/describe-experiment";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { me } = defineProps<{ me: Me }>();

const CHOICES: readonly { kind: ExperimentKind; label: string; text: string }[] = [
  { kind: "resend", label: "Send again", text: "The last event arrives 10 more times." },
  {
    kind: "shuffle",
    label: "Shuffle",
    text: "Every event of the last month arrives again, in a random order.",
  },
  { kind: "crash", label: "Crash it", text: "The server stops in the middle of the next event." },
];

const name = useId();
const attempt = useExperiment();
const isBusy = computed(
  () => attempt.isPending || me.moving_to !== null || isRunning(me.experiment),
);
</script>

<template>
  <section :aria-labelledby="name" class="rounded-panel bg-wash px-6 pt-5.5 pb-6">
    <div class="flex flex-wrap items-baseline justify-between gap-x-5">
      <h3 :id="name" class="text-lead">Try to break it</h3>
      <a
        class="text-small"
        href="https://github.com/Artificed/Evergreen/blob/main/backend/src/evergreen/processor/process.py"
      >
        See the code
      </a>
    </div>
    <ul class="mt-3.5 grid gap-x-7 gap-y-5 md:grid-cols-3">
      <li
        v-for="{ kind, label, text } in CHOICES"
        :key="kind"
        class="max-md:grid max-md:grid-cols-[7.5rem_1fr] max-md:items-center max-md:gap-4"
      >
        <ActionButton
          :aria-describedby="`${name}-${kind}`"
          :busy="attempt.running === kind"
          :disabled="isBusy"
          class="w-full"
          look="plain"
          waiting="Starting…"
          @click="attempt.start(kind)"
        >
          {{ label }}
        </ActionButton>
        <p :id="`${name}-${kind}`" class="text-small md:mt-2.5">{{ text }}</p>
      </li>
    </ul>
    <p
      class="font-semibold not-empty:mt-5 not-empty:border-t not-empty:border-rule not-empty:pt-4"
      role="status"
    >
      <template v-if="me.experiment">{{ describeExperiment(me.experiment) }}</template>
    </p>
    <ErrorText :error="attempt.error" />
  </section>
</template>
