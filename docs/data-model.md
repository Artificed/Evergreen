# Data model

Everything about billing is in one DynamoDB table for each environment, like `evergreen-staging-app`. These are the questions the app asks, and the keys come from them. A second table only holds [saved answers](#saved-answers).

## Access patterns

| Question | Asked by | Built in |
| --- | --- | --- |
| Store a Stripe event once, and count how often it arrives | Webhook | Phase 2 |
| Was this Stripe event already handled? | Processor | Phase 3 |
| What are a customer's profile, subscription and access? | Processor, access check, customer page | Phase 3 |
| Which customer has this Stripe customer ID or test clock ID? | Processor | Phase 3 |
| Which messages were saved between two moments? | `publish_again.py` | Phase 3 |
| What is in a customer's timeline and invoices, newest first? | Customer page | Phase 4 |
| What did this preview show, and is another change of this customer still running? | Checkout, plan changes | Phase 4 |
| How many demo accounts were started today, by everyone and by this visitor? | Demo accounts | Phase 4 |
| What is in a customer's inbox, newest first? | Customer page | Phase 5 |
| Was this email already written, or this step of a late payment already saved? | Emails, late payment workflow | Phase 5 |
| Which late payments of this customer are waiting for their next day? | Late payment workflow | Phase 5 |
| Is a demo customer's next payment meant to fail, and is the test clock still moving? | Demo controls, customer page | Phase 5 |
| Which experiment did a demo customer start, and how far is it? | Processor, customer page | Phase 6 |
| What are a customer's messages with the assistant, newest first? | Customer page, assistant | Phase 7 |
| Which customers are there, newest first? | Operator page | Phase 6 |
| Which events failed three times, for everybody or for one customer? | Operator page | Phase 6 |
| Which refund requests are waiting? | Operator page | Phase 7 |

## Keys

Every row has a partition key `pk` and a sort key `sk`. Rows with the same `pk` are stored together, sorted by `sk`, so one query can read all of them or only those that start with the same text.

| Row | `pk` | `sk` | Status |
| --- | --- | --- | --- |
| Stripe event | `EVENT#<Stripe event ID>` | `EVENT` | Built |
| Profile, subscription and access | `CUSTOMER#<our customer ID>` | `NOW#PROFILE`, `NOW#SUBSCRIPTION`, `NOW#ACCESS` | Built |
| Failing card, moving test clock and last experiment of a demo customer | `CUSTOMER#<our customer ID>` | `NOW#CARD`, `NOW#MOVE`, `NOW#EXPERIMENT` | Built |
| Timeline | `CUSTOMER#<our customer ID>` | `TIMELINE#<time>#<event ID>` | Built |
| Invoices | `CUSTOMER#<our customer ID>` | `INVOICE#<time it was finalized>#<Stripe invoice ID>` | Built |
| Inbox | `CUSTOMER#<our customer ID>` | `INBOX#<time>#<event ID>` | Built |
| Something that Evergreen did itself, like sending a reminder | `CUSTOMER#<our customer ID>` | `DONE#<event ID>` | Built |
| Messages of the assistant | `CUSTOMER#<our customer ID>` | `MESSAGE#<time>#<ID>` | Planned |
| Late payment that waits for its next day | `WAIT#<our customer ID>` | `<Stripe invoice ID>` | Built |
| Preview of a plan change | `CHANGE#<our customer ID>` | `PREVIEW#<preview ID>` | Built |
| The change that is running | `CHANGE#<our customer ID>` | `LOCK` | Built |
| Demo accounts of a day | `LIMIT#DEMO#<day>` | `EVERYONE`, `VISITOR#<code for the address>` | Built |
| Lookup by a Stripe ID | `STRIPE#<customer or clock ID>` | `STRIPE` | Built |
| Message for the event bus | `OUTBOX#<day>` | `<time>#<event ID>` | Built |

- An event ID is either from Stripe, like `evt_1`, or from Evergreen, like `late_payment_reminder_in_1`.
- One query for everything that starts with `NOW#` answers the access check.
- The time is at the start of a sort key, so a query that reads backwards gives the newest rows first.
- The lookup is a row and not an index, because an index is updated a moment later than the table. A customer's first event could arrive in that moment.
- Previews and the lock have a key of their own, so the API may write them without a permission for the rows of a customer. It may only write those in the transaction that adds a new customer.
- The late payment workflow always asks about one customer, so the waits of a customer are stored together and need no index.

## Lists

The index `lists` has the rows that are on a list, sorted so that one query reads them newest first. A row gets on a list with these two fields, and gets off it when they are removed.

| List | Rows | `listed_in` | `listed_by` |
| --- | --- | --- | --- |
| Customers | `NOW#PROFILE` | `CUSTOMERS` | `<time it was created>#<our customer ID>` |
| Failed events | `EVENT` | `FAILED_EVENTS` | `<our customer ID>#<time of the last try>#<event ID>` |
| Refund requests that are waiting | Planned | | |

- The index only copies the values in [`listed-values.json`](../infrastructure/modules/evergreen/listed-values.json), and never the body of an event.
- The failed events of a customer are together, so a visitor's list is one query that starts with their own ID.
- An event of a customer that Evergreen doesn't know has the Stripe customer ID at the start instead.
- The index is updated a moment after the table.

## A stored event

| Field | What it holds |
| --- | --- |
| `body` | Exactly what Stripe sent |
| `type`, `created`, `api_version` | Copied from the body |
| `group` | The Stripe customer, or the ID of the object itself when it has no customer |
| `deliveries` | How often this event arrived |
| `received_at` | When it arrived for the first time |
| `done_at`, `outcome` | When the processor finished it, and whether it was `applied` or belonged to an `unknown_customer` or an `expired_customer` |
| `repeats` | How often the processor got it again after that |
| `failed_at`, `failed_with`, `tries`, `customer_id` | When the third try failed, the name of the error, how many tries it was, and our ID of the customer. They stay when the event works later |
| `expires_at` | When DynamoDB may delete it, 30 days after it arrived |

When the webhook stores a repeat, only `deliveries` goes up and every other field keeps its first value. The 30 days are as long as the Stripe CLI can send an event again.

DynamoDB deletes expired rows some time after `expires_at`, so code that lists rows has to leave out the expired ones itself.

## A customer

| Row | What it holds |
| --- | --- |
| `NOW#PROFILE` | The Stripe customer ID, the test clock ID and when the customer was created |
| `NOW#SUBSCRIPTION` | The latest subscription and features from Stripe, the time on the test clock, the version, and a fingerprint of each invoice |
| `NOW#ACCESS` | What was decided from it: the plan, the features, whether it's read only, the banner and `valid_until` |
| `NOW#CARD` | The card that makes the next payment fail, and since when. It's empty again after the customer has added another card |
| `NOW#MOVE` | Where the test clock is going, and when to stop waiting for it |
| `NOW#EXPERIMENT` | The last [experiment](adr/0047-experiments-use-the-real-queue.md): its kind, how many events were sent, the numbers of those that were handled and of those that changed something, and the event that crashed |
| `TIMELINE#...` | One entry for each event, with its source, the state before and after it, the list of fields that changed, the invoices that are new or different, how many tries it took, and whether it had been handled before |
| `INVOICE#...` | The number, status, amounts and lines of one invoice, and the links to its page and PDF at Stripe |
| `INBOX#...` | The kind, subject and text of an email, and the time on the customer's clock when it was due |
| `DONE#...` | When Evergreen saved this step |

The access changes when the 7 days of grace are over, and no event arrives at that moment. Code that needs the access reads `NOW#SUBSCRIPTION` and calls `access_now` in `domain/customers.py`.

A demo customer has an `expires_at` on all of these rows, 24 hours after it was created. The two lookup rows stay 3 days longer, so an event that arrives after that belongs to an expired customer and not to an unknown one.

## One change

The processor saves everything about an event in one transaction, so either all of it is there or nothing:

1. The event gets `done_at`, if it doesn't have it yet, and leaves the list of failed events. An event that a shuffle sends again already has it, so its number goes into `NOW#EXPERIMENT` instead, if it isn't there yet.
2. `NOW#SUBSCRIPTION` gets the new state and the next version, if the version is still the one that was read before.
3. `NOW#ACCESS` gets the new access.
4. The timeline gets a new entry.
5. The outbox gets the same entry as a message, which the table's stream passes on to the publisher.
6. Each invoice that is new or different gets saved.

Evergreen's own steps, like a reminder, are saved in the same way. They have a new `DONE#` row in place of `done_at`, so a step that comes again is refused, and an email for the inbox in place of the invoices.

A message is kept for 30 days, or as long as the customer when it's a demo customer. When `publish_again.py` sends a message again, it moves the row to the current time.

## A late payment that waits

| Field | What it holds |
| --- | --- |
| `step` | The step that comes after the wait, `reminder` or `read_only` |
| `token` | The task token that lets the workflow go on. The API may read the step, but not the token |
| `expires_at` | When DynamoDB may delete it, 30 days after the wait started or with the demo customer |

When the wait is over, the step and the token are removed.

## A plan change

| Row | What it holds | How long it counts |
| --- | --- | --- |
| `PREVIEW#...` | The new plan and seats, the price from Stripe with its lines, the time it was calculated for, and a fingerprint of the subscription | 15 minutes |
| `LOCK` | A random name of the request that has it | Until that request ends, or 1 minute after a crash |

## Saved answers

The table `evergreen-<environment>-idempotency` belongs to Powertools. Its key is the name of the route with a hash of the customer and the `Idempotency-Key`, and it keeps an answer for 24 hours. Tokens are never in it.
