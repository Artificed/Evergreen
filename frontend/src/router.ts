import { createRouter, type RouterHistory } from "vue-router";
import AccountOverview from "@/account/account-overview.vue";
import AccountPage from "@/account/account-page.vue";
import PlanPage from "@/account/plan-page.vue";
import HealthPage from "@/health/health-page.vue";
import { watchMoves } from "@/lib/use-arrival";
import CustomerPage from "@/operator/customer-page.vue";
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
      { path: "/operator", component: OperatorPage },
      { path: "/operator/customers/:id", component: CustomerPage, props: true },
      { path: "/operator/health", component: HealthPage },
      { path: "/:address(.*)*", component: MissingPage },
    ],
    scrollBehavior: (to, from, saved) => saved ?? (to.path === from.path ? false : { top: 0 }),
  });
  watchMoves(router);
  return router;
}
