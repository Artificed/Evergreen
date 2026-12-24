<script setup lang="ts">
import { useLogOut } from "@/operator/queries";
import ErrorText from "@/ui/error-text.vue";

const logout = useLogOut();

function leave() {
  if (!logout.isPending) {
    logout.start();
  }
}
</script>

<template>
  <button
    :aria-disabled="logout.isPending || undefined"
    class="nav-item cursor-pointer"
    type="button"
    @click="leave"
  >
    {{ logout.isPending ? "Logging out…" : "Log out" }}
  </button>
  <ErrorText :error="logout.error" class="sm:text-right" />
</template>
