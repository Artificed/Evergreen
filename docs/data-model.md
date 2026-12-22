# Data model

Everything about billing is in one DynamoDB table for each environment, like `evergreen-staging-app`. These are the questions the app asks, and the keys come from them.

## Access patterns

| Question | Asked by | Built in |
| --- | --- | --- |
| Store a Stripe event once, and count how often it arrives | Webhook | Phase 2 |
| Was this Stripe event already handled? | Processor | Phase 3 |
| What are a customer's profile, subscription and access? | Processor, access check, customer page | Phase 3 |
| Which customer has this Stripe customer ID or test clock ID? | Processor | Phase 3 |
| Which messages were saved between two moments? | `publish_again.py` | Phase 3 |
| What is in a customer's timeline, invoices, inbox and messages, newest first? | Customer page, assistant | Phases 4 to 7 |
| Which waiting workflow steps are due for this clock? | Late payment workflow | Phase 5 |
| Which refund requests are waiting? | Operator page | Phase 7 |

## Keys

Every row has a partition key `pk` and a sort key `sk`. Rows with the same `pk` are stored together, sorted by `sk`, so one query can read all of them or only those that start with the same text.

| Row | `pk` | `sk` | Status |
| --- | --- | --- | --- |
| Stripe event | `EVENT#<Stripe event ID>` | `EVENT` | Built |
| Profile, subscription and access | `CUSTOMER#<our customer ID>` | `NOW#PROFILE`, `NOW#SUBSCRIPTION`, `NOW#ACCESS` | Built |
| Timeline | `CUSTOMER#<our customer ID>` | `TIMELINE#<time>#<Stripe event ID>` | Built |
| Invoices, inbox and messages of the assistant | `CUSTOMER#<our customer ID>` | `INVOICE#<time>#<ID>`, and the same for the others | Planned |
| Lookup by a Stripe ID | `STRIPE#<customer or clock ID>` | `STRIPE` | Built |
| Message for the event bus | `OUTBOX#<day>` | `<time>#<Stripe event ID>` | Built |

- One query for everything that starts with `NOW#` answers the access check.
- The time is at the start of a sort key, so a query that reads backwards gives the newest rows first.
- The lookup is a row and not an index, because an index is updated a moment later than the table. A customer's first event could arrive in that moment.
- Waiting steps and refund requests get one index that only holds the rows that are waiting. It can be added to a table that already has data, so it comes with the phase that needs it.

## A stored event

| Field | What it holds |
| --- | --- |
| `body` | Exactly what Stripe sent |
| `type`, `created`, `api_version` | Copied from the body |
| `group` | The Stripe customer, or the ID of the object itself when it has no customer |
| `deliveries` | How often this event arrived |
| `received_at` | When it arrived for the first time |
| `done_at`, `outcome` | When the processor finished it, and whether it was `applied` or belonged to an `unknown_customer` |
| `repeats` | How often the processor got it again after that |
| `expires_at` | When DynamoDB may delete it, 30 days after it arrived |

When the webhook stores a repeat, only `deliveries` goes up and every other field keeps its first value. The 30 days are as long as the Stripe CLI can send an event again.

DynamoDB deletes expired rows some time after `expires_at`, so code that lists rows has to leave out the expired ones itself.

## A customer

| Row | What it holds |
| --- | --- |
| `NOW#PROFILE` | The Stripe customer ID, the test clock ID and when the customer was created |
| `NOW#SUBSCRIPTION` | The latest subscription and features from Stripe, the time on the test clock, and the version |
| `NOW#ACCESS` | What was decided from it: the plan, the features, whether it's read only, the banner and `valid_until` |
| `TIMELINE#...` | One entry for each event, with the state before and after it and the list of fields that changed |

The access changes when the 7 days of grace are over, and no event arrives at that moment. Code that needs the access reads `NOW#SUBSCRIPTION` and calls `access_now` in `domain/customers.py`.

A demo customer has an `expires_at` on all of these rows, 24 hours after it was created.

## One change

The processor saves everything about an event in one transaction, so either all of it is there or nothing:

1. The event gets `done_at`, if it doesn't have it yet.
2. `NOW#SUBSCRIPTION` gets the new state and the next version, if the version is still the one that was read before.
3. `NOW#ACCESS` gets the new access.
4. The timeline gets a new entry.
5. The outbox gets the same entry as a message, which the table's stream passes on to the publisher.

A message is kept for 30 days, or as long as the customer when it's a demo customer. When `publish_again.py` sends a message again, it moves the row to the current time.
