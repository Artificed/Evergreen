import { VueQueryPlugin } from "@tanstack/vue-query";
import { userEvent } from "@testing-library/user-event";
import { HttpResponse, http } from "msw/http";
import { createApp, nextTick } from "vue";
import { createMemoryHistory } from "vue-router";
import { makeQueryClient } from "@/api/queries";
import { demoVisit } from "@/api/visit";
import App from "@/app.vue";
import { makeRouter } from "@/router";
import { FakeApi } from "@/testing/fake-api";
import { TOMORROW } from "@/testing/fixtures";
import { mount } from "@/testing/mount";
import { server } from "@/testing/server";

export function openPage(address: string, changes: Partial<FakeApi> = {}) {
  const api = Object.assign(new FakeApi(), changes);
  server.use(
    http.all("*/v1/*", async ({ request }) => {
      const text = await request.text();
      const { body, status } = api.answer(request.method, request.url, text && JSON.parse(text));
      return HttpResponse.json(body as object, { status });
    }),
  );
  if (api.signedIn) {
    demoVisit.remember(TOMORROW);
  }
  const queryClient = makeQueryClient();
  const history = createMemoryHistory();
  history.replace(address);
  mount(createApp(App).use(makeRouter(history)).use(VueQueryPlugin, { queryClient }));
  return {
    api,
    user: userEvent.setup(),
    look: async (news: Partial<FakeApi>) => {
      Object.assign(api, news);
      await queryClient.refetchQueries({ queryKey: ["me"] });
      await nextTick();
    },
  };
}
