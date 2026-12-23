<script setup lang="ts">
import { ref, useId, watch } from "vue";
import ActionButton from "@/ui/action-button.vue";

const { search } = defineProps<{ search: string }>();
const emit = defineEmits<{ search: [text: string] }>();

const field = useId();
const text = ref(search);

watch(
  () => search,
  (searched) => {
    text.value = searched;
  },
);
</script>

<template>
  <form class="flex flex-wrap items-end gap-3" @submit.prevent="emit('search', text.trim())">
    <div class="grow basis-72 sm:max-w-120">
      <label :for="field" class="mb-1.5 block">Whole ID of a customer or a test clock</label>
      <input
        :id="field"
        v-model="text"
        autocapitalize="none"
        autocomplete="off"
        class="min-h-11 w-full rounded-button border border-ink px-3"
        maxlength="255"
        spellcheck="false"
        type="text"
      >
    </div>
    <ActionButton type="submit">Find</ActionButton>
    <ActionButton v-if="search" look="plain" @click="emit('search', '')">Show all</ActionButton>
  </form>
</template>
