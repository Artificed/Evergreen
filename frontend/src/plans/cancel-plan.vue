<script setup lang="ts">
import { computed } from "vue";
import { type Me, useCancel } from "@/api/queries";
import { formatLongDay } from "@/lib/format";
import { planOf } from "@/plans/plans";
import ActionButton from "@/ui/action-button.vue";
import AlertDialog from "@/ui/alert-dialog.vue";
import ErrorText from "@/ui/error-text.vue";

const { me } = defineProps<{ me: Me }>();
const emit = defineEmits<{ news: [text: string] }>();

const cancel = useCancel();
const name = computed(() => planOf(me.plan).name);
const ends = computed(() =>
  me.next_payment_at ? `until ${formatLongDay(me.next_payment_at)}` : "for now",
);

const confirm = () =>
  cancel.start(undefined, () => emit("news", `Stripe is cancelling ${name.value}`));
</script>

<template>
  <AlertDialog
    :text="`You keep everything in ${name} ${ends}, and no more payments are taken. Nothing gets deleted, and you can change your mind before then.`"
    :title="`Cancel ${name}?`"
  >
    <template #trigger>
      <ActionButton look="plain">Cancel {{ name }}</ActionButton>
    </template>
    <ActionButton :busy="cancel.isPending" waiting="Cancelling…" @click="confirm">
      Cancel {{ name }}
    </ActionButton>
    <template #keep>
      <ActionButton look="plain">Keep {{ name }}</ActionButton>
    </template>
    <template #after><ErrorText :error="cancel.error" /></template>
  </AlertDialog>
</template>
