<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { inboxQuery } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { formatDay } from "@/lib/format";
import { emailAnchor } from "@/timeline/email-anchor";
import LoadedSection from "@/ui/loaded-section.vue";

const { version } = defineProps<{ version: number }>();

const inbox = useLastLoaded(useQuery(() => inboxQuery(version)));
</script>

<template>
  <LoadedSection v-slot="{ data: emails }" :query="inbox" height="mt-4 h-28">
    <p v-if="emails.length === 0" class="mt-3">
      No emails yet. Receipts and reminders end up here, and none of them are really sent.
    </p>
    <template v-else>
      <p class="mt-3">Evergreen's emails to you end up here. None of them are really sent.</p>
      <ul class="mt-4 border-b border-rule">
        <li v-for="{ at, id, subject, text } in emails" :key="id" class="border-t border-rule">
          <details>
            <summary class="group flex cursor-pointer list-none justify-between gap-4 py-2.5">
              <span
                class="underline decoration-1 underline-offset-[0.2em] group-hover:decoration-2"
              >
                {{ subject }}
              </span>
              <span class="shrink-0 text-soft">{{ formatDay(at) }}</span>
            </summary>
            <p :id="emailAnchor(id)" class="scroll-mt-16 pb-4 whitespace-pre-line">{{ text }}</p>
          </details>
        </li>
      </ul>
    </template>
  </LoadedSection>
</template>
