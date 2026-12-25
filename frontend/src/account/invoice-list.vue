<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { stateOf } from "@/account/account-state";
import { describeInvoice } from "@/account/describe-invoice";
import { type Invoice, invoicesQuery, type Me } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { formatDay } from "@/lib/format";
import LoadedSection from "@/ui/loaded-section.vue";

const { me } = defineProps<{ me: Me }>();

const REFUND_MS = 14 * 86_400_000;

const isRefundable = ({ amount_paid, paid_at, refunded }: Invoice) =>
  amount_paid > refunded && Date.parse(me.now) < Date.parse(paid_at ?? me.now) + REFUND_MS;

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
        <tr v-for="invoice in data" :key="invoice.id" class="border-t border-rule">
          <th class="py-2.5 text-left font-normal" scope="row">
            <a
              v-if="invoice.page_url"
              :aria-label="`Invoice of ${formatDay(invoice.finalized_at)} on Stripe's page`"
              :href="invoice.page_url"
              rel="noreferrer"
              target="_blank"
            >
              {{ formatDay(invoice.finalized_at) }}
            </a>
            <template v-else>{{ formatDay(invoice.finalized_at) }}</template>
          </th>
          <td class="py-2.5 text-right whitespace-nowrap">
            {{ describeInvoice(invoice).amount }}
          </td>
          <td
            :class="{ 'text-alarm': invoice.status === 'open' && me.banner }"
            class="w-32 py-2.5 text-right"
          >
            {{ describeInvoice(invoice).status }}
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="hasLeftovers" class="mt-3">Your card won't be charged for unpaid invoices anymore.</p>
    <p v-if="data.some(isRefundable)" class="mt-3">
      The assistant can ask for a refund up to 14 days after a payment.
    </p>
  </LoadedSection>
</template>
