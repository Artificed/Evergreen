# Data model

Everything about billing is in one DynamoDB table for each environment, like `evergreen-staging-app`. These are the questions the app asks, and the keys come from them.

## Access patterns

| Question | Asked by | Built in |
| --- | --- | --- |
| Store a Stripe event once, and count how often it arrives | Webhook | Phase 2 |
| Was this Stripe event already handled? | Processor | Phase 3 |
| What are a customer's profile, subscription and access? | Access check, customer page | Phase 3 |
| Which customer has this Stripe customer ID or test clock ID? | Processor | Phase 3 |
| What is in a customer's timeline, invoices, inbox and messages, newest first? | Customer page, assistant | Phases 3 to 7 |
| Which waiting workflow steps are due for this clock? | Late payment workflow | Phase 5 |
| Which refund requests are waiting? | Operator page | Phase 7 |

## Keys

Every row has a partition key `pk` and a sort key `sk`. Rows with the same `pk` are stored together, sorted by `sk`, so one query can read all of them or only those that start with the same text.

| Row | `pk` | `sk` | Status |
| --- | --- | --- | --- |
| Stripe event | `EVENT#<Stripe event ID>` | `EVENT` | Built |
| Profile, subscription and access | `CUSTOMER#<our customer ID>` | `NOW#PROFILE`, `NOW#SUBSCRIPTION`, `NOW#ACCESS` | Planned |
| Timeline, invoices, inbox and messages | `CUSTOMER#<our customer ID>` | `TIMELINE#<time>#<ID>`, and the same for the others | Planned |
| Lookup by a Stripe ID | `STRIPE#<customer or clock ID>` | `STRIPE` | Planned |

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
| `expires_at` | When DynamoDB may delete it, 30 days after it arrived |

A repeat only raises `deliveries`, and every other field keeps its first value. The 30 days are as long as the Stripe CLI can send an event again.

DynamoDB deletes expired rows some time after `expires_at`, so code that lists rows has to leave out the expired ones itself.
