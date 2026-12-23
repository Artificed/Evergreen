# 34. A new card pays a late invoice right away

Accepted on 22 December 2026.

## Problem

When a customer with a late payment adds a new card, Stripe only uses it at its next planned try. In the sandbox on 22 December 2026 that was almost two days after the first one. Until then the warning stays, and the account can even become read only.

## Options

- Wait for Stripe's next try
- Send the customer to the page of the invoice to pay it there
- Charge the invoice as soon as there is a new card

## Choice

The function `collector` listens for a new default card of a customer with a late payment and asks Stripe to charge the open invoices, starting with the oldest. It stops when the card is declined. Stripe also reports a change of the customer after every failed payment, so only an event with a different default card counts.

The invoice of an upgrade that waits for its payment is left out, because the customer can still decide against it. Every charge has a key made from the event and the invoice, so the same message can't charge twice.

## Downside

The collector uses the API's Stripe key, which can do more than pay invoices. When the new card is declined too, nothing tells the customer except that the warning stays.
