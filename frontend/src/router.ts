import { createRouter, type RouterHistory } from "vue-router";
import AccountOverview from "@/account/account-overview.vue";
import AccountPage from "@/account/account-page.vue";
import PlanPage from "@/account/plan-page.vue";
import { CHAT, watchChat } from "@/assistant/chat";
import SiteHealth from "@/health/site-health.vue";
import { watchNavigation } from "@/lib/use-focus-on-navigation";
import CustomerPage from "@/operator/customer-page.vue";
import OperatorOverview from "@/operator/operator-overview.vue";
import OperatorPage from "@/operator/operator-page.vue";
import StartPage from "@/start/start-page.vue";
import MissingPage from "@/ui/missing-page.vue";

export function makeRouter(history: RouterHistory) {
  const router = createRouter({
    history,
    routes: [
      { path: "/", component: StartPage },
      {
        path: "/account",
        component: AccountPage,
        children: [
          { path: "", name: "account", component: AccountOverview },
          { path: "plan", name: "plan", component: PlanPage },
        ],
      },
      {
        path: "/operator",
        component: OperatorPage,
        children: [
          { path: "", component: OperatorOverview },
          { path: "customers/:id", component: CustomerPage, props: true },
        ],
      },
      { path: "/health", component: SiteHealth },
      { path: "/:address(.*)*", component: MissingPage },
    ],
    scrollBehavior: (to, from, saved) => {
      if (to.path !== from.path) {
        return saved ?? { top: 0 };
      }
      return from.hash === CHAT ? false : (saved ?? false);
    },
  });
  watchNavigation(router);
  watchChat(router);
  return router;
}
