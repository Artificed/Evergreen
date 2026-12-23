# 44. The page asks again instead of waiting for a message

Accepted on 22 December 2026.

## Problem

An account changes a few seconds after the visitor has paid at Stripe, and the page should show that without a reload.

## Options

- A WebSocket API in API Gateway
- AppSync Events
- Ask the API again every few seconds

## Choice

The page asks for `GET /v1/me` every 2 seconds in the first two minutes after a visit or an action, and every 10 seconds after that. It stops while the tab is in the background. The answer has a version that goes up with each change, and the page only loads the timeline and the invoices again when it's a new one.

Without an answer after 10 seconds, the page asks again. It keeps what it has already loaded and says that this can be out of date.

## Downside

Most answers have no news in them, and a change that nobody asked for can show up 10 seconds late. With many visitors at the same time, a connection for each of them would cost less.
