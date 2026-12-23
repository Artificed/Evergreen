import "@/styles.css";
import { VueQueryPlugin } from "@tanstack/vue-query";
import { createApp } from "vue";
import { createWebHistory } from "vue-router";
import { makeQueryClient } from "@/api/queries";
import App from "@/app.vue";
import { makeRouter } from "@/router";

createApp(App)
  .use(makeRouter(createWebHistory()))
  .use(VueQueryPlugin, { queryClient: makeQueryClient() })
  .mount("#root");
