import { VueQueryPlugin } from "@tanstack/vue-query";
import { userEvent } from "@testing-library/user-event";
import { HttpResponse, http } from "msw/http";
import { createApp, nextTick } from "vue";
import { createMemoryHistory } from "vue-router";
import { makeQueryClient } from "@/api/queries";
import { demoVisit, operatorVisit } from "@/api/visit";
import App from "@/app.vue";
import { makeRouter } from "@/router";
import { FakeApi } from "@/testing/fake-api";
import { TOMORROW } from "@/testing/fixtures";
import { mount } from "@/testing/mount";
import { server } from "@/testing/setup";

export function openPage(address: string, changes: Partial<FakeApi> = {}) {
  const api = Object.assign(new FakeApi(), changes);
  server.use(
    http.all("*/v1/*", async ({ request }) => {
      const text = await request.text();
      const login = request.headers.get("Authorization");
      const { method, url } = request;
      await api.wait(method, url);
      const { body, status } = api.answer(method, url, text && JSON.parse(text), login);
      return body === null
        ? new HttpResponse(null, { status })
        : HttpResponse.json(body as object, { status });
    }),
  );
  if (api.signedIn) {
    demoVisit.remember(TOMORROW);
  }
  if (api.isOperator) {
    operatorVisit.remember(TOMORROW);
  }
  const queryClient = makeQueryClient();
  const history = createMemoryHistory();
  history.replace(address);
  mount(createApp(App).use(makeRouter(history)).use(VueQueryPlugin, { queryClient }));
  return {
    api,
    user: userEvent.setup(),
    goBack: () => history.go(-1),
    look: async (news: Partial<FakeApi>, at = "me") => {
      Object.assign(api, news);
      await queryClient.refetchQueries({ queryKey: [at] });
      await nextTick();
    },
  };
}
