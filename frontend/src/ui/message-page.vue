<script setup lang="ts">
import type { Tone } from "@/account/account-state";
import PageTitle from "@/ui/page-title.vue";

type Props = { title: string; text?: string | undefined; tone?: Tone };

const { text, title, tone = "quiet" } = defineProps<Props>();
</script>

<template>
  <main class="page-width pb-24">
    <PageTitle :tab="title" :text="text" :title="title" :tone="tone"><slot /></PageTitle>
  </main>
</template>
