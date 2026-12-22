# 17. Every event becomes one message with the state before and after it

Accepted on 22 December 2026.

## Problem

The emails, the late payment workflow and the timeline all need to know what an event did. Some events change nothing for the customer.

## Options

- A different message for each kind of change, like "access lost" or "plan changed"
- A message with only the customer's ID, so every listener reads the table for the rest
- One message for each event, with the state before and after it and a list of the fields that changed

## Choice

One message for each event. It has the ID of the Stripe event, our customer ID, the version, both states and the list of changed fields, and it's also saved as the entry in the customer's timeline. A rule on the bus can filter on any of these fields, so the late payment workflow can start when `subscription.status` changed to `past_due`.

An event that changed nothing also gets a message, with an empty list. A listener can see from the versions that nothing is missing, and the timeline shows every event.

The message has no personal data in it, only IDs, plans, statuses and dates.

## Downside

The fields of the message can't be renamed without looking at every rule and listener. A message is also bigger than what most listeners need.
