# 52. Each role gets its own view of the operator page

Accepted on 23 December 2026.

## Problem

Visitors can open the operator page to see how it works, but only with their own demo account in it. An operator sees everybody. Both use the same routes, so one forgotten check would show a visitor somebody else.

## Options

- Check the role in every query
- Separate routes for visitors
- One object for each role that knows what it may show

## Choice

Every request to these routes first gets a view, and all it can show comes from there. The one for an operator reads any customer. The one for a visitor is made from the customer in the access token and knows nobody else, so an ID from the address or the search box is only compared with it and never looked up. Somebody else's ID gives the same 404 as one that doesn't exist.

Only an operator can send failed events back.

A test calls every route as a visitor with the IDs of somebody else, and checks that they are neither in the answer nor in any request to AWS or Stripe.

## Downside

Every new question for the operator page has to be written twice.
