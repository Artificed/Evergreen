<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { stateOf } from "@/account/account-state";
import { type Invoice, invoicesQuery, type Me } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { formatDay, formatMoney } from "@/lib/format";
import LoadedSection from "@/ui/loaded-section.vue";

const { me } = defineProps<{ me: Me }>();

const STATUS: Record<Invoice["status"], string> = {
  open: "Not paid",
  paid: "Paid",
  uncollectible: "Given up",
  void: "Cancelled",
};

const invoices = useLastLoaded(useQuery(() => invoicesQuery(me.version)));
const hasLeftovers = computed(
  () =>
    stateOf(me).kind === "ended" && (invoices.data ?? []).some(({ status }) => status === "open"),
);
</script>

<template>
  <LoadedSection v-slot="{ data }" :query="invoices" height="mt-4 h-28">
    <p v-if="data.length === 0" class="mt-3">There are no invoices yet.</p>
    <table v-else class="numbers mt-4 w-full border-b border-rule">
      <caption class="sr-only">
        Your invoices, newest first
      </caption>
      <tbody>
        <tr
          v-for="{ currency, finalized_at, id, page_url, status, total } in data"
          :key="id"
          class="border-t border-rule"
        >
          <th class="py-2.5 text-left font-normal" scope="row">
            <a
              v-if="page_url"
              :aria-label="`Invoice of ${formatDay(finalized_at)} on Stripe's page`"
              :href="page_url"
              rel="noreferrer"
              target="_blank"
            >
              {{ formatDay(finalized_at) }}
            </a>
            <template v-else>{{ formatDay(finalized_at) }}</template>
          </th>
          <td class="py-2.5 text-right whitespace-nowrap">{{ formatMoney(total, currency) }}</td>
          <td
            :class="{ 'text-alarm': status === 'open' && me.banner }"
            class="w-22 py-2.5 text-right"
          >
            {{ STATUS[status] }}
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="hasLeftovers" class="mt-3">
      What isn't paid is from a plan that has ended. Your card won't be charged for it anymore.
    </p>
  </LoadedSection>
</template>
