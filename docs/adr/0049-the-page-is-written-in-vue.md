# 49. The page is written in Vue

Accepted on 23 December 2026.

## Problem

The page changes while somebody looks at it. The account, the chart and the list of events follow what Stripe sends without a reload, and a skip ahead moves the chart day by day. Next to that there are forms, a dialog and the pages behind a login.

## Options

- HTML from the server with a little JavaScript
- React
- Vue

## Choice

The page is written in Vue 3 with single file components and strict TypeScript, and Vite turns it into plain files. HTML from the server would need a second way to update what is already on the screen. React and Vue can both do everything the page needs, so between those two it's a matter of taste.

[TanStack Query](https://tanstack.com/query/latest/docs/framework/vue/overview) asks the API again and shares the answers between the parts of the page. [Reka UI](https://reka-ui.com/docs/components/alert-dialog) takes care of the focus and the keyboard in the dialog, without a look of its own. The styles are Tailwind CSS with a small set of colors and text sizes. `vue-tsc` checks the types in the templates too, so a field that the API renames fails the build there as well.

## Downside

[Biome's support for Vue](https://biomejs.dev/introduction/language-support/) is still experimental. It checks and formats the templates, but an update can change what it reports. `vue-tsc` can't start with TypeScript 7 yet, so the page stays on TypeScript 6 until it can.
