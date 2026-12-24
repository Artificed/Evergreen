<script setup lang="ts">
import { RouterLink } from "vue-router";
</script>

<template>
  <footer class="mb-(--floor) border-t border-rule">
    <div
      class="page-width flex gap-x-7.5 gap-y-1 py-6 text-small text-soft max-sm:flex-col max-sm:items-start"
    >
      <a class="nav-item" href="https://github.com/Artificed/Evergreen">Code on GitHub</a>
      <RouterLink class="nav-item" to="/health">Health of the site</RouterLink>
    </div>
  </footer>
</template>
