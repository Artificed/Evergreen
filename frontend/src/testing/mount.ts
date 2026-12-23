import type { App } from "vue";

const mounted = new Set<App>();

export function mount(app: App) {
  app.mount(document.body.appendChild(document.createElement("div")));
  mounted.add(app);
}

export function unmountAll() {
  for (const app of mounted) {
    app.unmount();
  }
  mounted.clear();
  document.body.replaceChildren();
}
