# 26. Stripe's customer portal only has the card and the invoices

Accepted on 22 December 2026.

## Problem

Customers need a page to change their card, and card numbers shouldn't reach our code. Stripe's portal has that page, but it can also change plans and cancel, which would go around our preview.

## Options

- Leave every change to the portal
- Build our own page for the card with Stripe's form
- Use the portal for the card and the invoices, and our API for the plan

## Choice

In the portal, a customer can change the card and see the invoices, and everything else is turned off. `create_catalog.py` makes these settings together with the plans and marks them, so the API finds them without an ID that somebody has to copy.

`POST /v1/portal` opens the form for a new card directly, and Stripe sends the customer back to the page as soon as the card is saved. The form has payment methods of its own in Stripe's settings, with only cards turned on. With Stripe's default settings it also offered Cash App Pay and Amazon Pay.

Link is Stripe's own service that remembers a card, and for Link the form follows the default settings of the sandbox. With Link on, it offered a bank account and asked for a mobile number, and on a phone it didn't save the card without one. `create_catalog.py` therefore turns Link off in the default settings too. This was tried in the sandbox on 23 December 2026. With Link on, 3 of 3 cards were saved on a computer and none of 3 on a phone's screen. With Link off, all 4 were saved, 2 on each.

Checkout saves the card on the subscription, and Stripe uses that one before the customer's own card, while the portal changes the customer's own card. The API therefore moves the card from the subscription to the customer before it opens the portal. This was tried in the sandbox on 22 December 2026. The next payment used the new card, and an upgrade that was still waiting for its payment stayed as it was.

## Downside

Customers leave our page to change their card. The default settings belong to the whole sandbox, so nothing else in it can use Link. Stripe also can't delete portal settings, only turn them off.
