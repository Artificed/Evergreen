# Database

Everything about billing is in one DynamoDB table for each environment, like `evergreen-staging-app`. A second one has [the saved answers](#saved-answers) of the API.

## Rows

`pk` is the partition key and `sk` the sort key. The last two columns have the Lambda functions that write a row, and how long it's kept.

| Row | `pk` | `sk` | Index | Written by | Kept |
| --- | --- | --- | --- | --- | --- |
| Customer with the IDs at Stripe | `CUSTOMER#<customer>` | `NOW#PROFILE` | `lists` | `api`, `reconciler` | With the account |
| Subscription | `CUSTOMER#<customer>` | `NOW#SUBSCRIPTION` | | Every change | With the account |
| Access | `CUSTOMER#<customer>` | `NOW#ACCESS` | | Every change | With the account |
| Card that makes the next payment fail | `CUSTOMER#<customer>` | `NOW#CARD` | | `api`, `processor` | With the account |
| Where the test clock is moving | `CUSTOMER#<customer>` | `NOW#MOVE` | | `api` | With the account |
| Last experiment | `CUSTOMER#<customer>` | `NOW#EXPERIMENT` | | `api`, `processor` | With the account |
| Number of questions to the assistant | `CUSTOMER#<customer>` | `NOW#ASSISTANT` | | `api`, `assistant` | With the account |
| Entry in the timeline | `CUSTOMER#<customer>` | `TIMELINE#<time>#<event>` | | Every change | With the account |
| Invoice | `CUSTOMER#<customer>` | `INVOICE#<time>#<invoice>` | | `processor`, `reconciler` | With the account |
| Email in the inbox | `CUSTOMER#<customer>` | `INBOX#<time>#<event>` | | `notifier`, `reminder` | With the account |
| Something Evergreen did itself, like an email | `CUSTOMER#<customer>` | `DONE#<event>` | | `api`, `assistant`, `notifier`, `reminder` | With the account |
| Question to the assistant and its answer | `CUSTOMER#<customer>` | `QUESTION#<question>` | `lists`, while it waits for a person | `api`, `assistant` | With the account |
| Refund | `CUSTOMER#<customer>` | `REFUND#<invoice>` | | `api`, `assistant`, `refunder` | With the account |
| Our ID for a customer or a test clock at Stripe | `STRIPE#<ID at Stripe>` | `STRIPE` | | `api`, `reconciler` | 3 days longer than the account |
| Event from Stripe | `EVENT#<event>` | `EVENT` | `lists`, after its last try failed | `webhook`, `processor` | 30 days |
| Message for EventBridge | `OUTBOX#<day>#<part>` | `<time>#<event>` | | Every change | With the account, at most 30 days |
| Lock while a request changes something at Stripe | `CHANGE#<customer>` | `LOCK` | | `api` | 1 minute |
| Price of a plan change | `CHANGE#<customer>` | `PREVIEW#<preview>` | | `api` | 15 minutes |
| Late payment that waits for its next day | `WAIT#<customer>` | `<invoice>` | | `timer`, `watcher` | With the account, at most 30 days |
| Number of new demo accounts | `LIMIT#DEMO#<day>` | `EVERYONE` or `VISITOR#<hash>` | | `api` | 2 days |
| Cost of the assistant | `LIMIT#ASSISTANT#<day>` | `EVERYONE` | | `api`, `assistant` | 32 days |
| Goals and alarms on the health page | `HEALTH` | `LATEST` | | `reporter` | Until the next check |
| Result of a comparison with Stripe | `RECONCILIATION` | `<time>` | | `reconciler` | 30 days |
| Demo account of the canary | `CANARY` | `ACCOUNT` | | `canary` | With the account |

Every change of an account is one transaction with the subscription, the access, an entry in the timeline and a message. `processor` makes one for an event from Stripe, `reconciler` when an account is different from Stripe, and `api`, `assistant`, `notifier` and `reminder` when Evergreen did something itself.

A demo account ends after 24 hours, and its rows have that moment in `expires_at`. DynamoDB can take a few days to delete them, so the code checks the time too when it reads them.

The role of each function only allows the partition keys that it needs, so `webhook` can write events and nothing else.

## Keys

- One query for the rows that start with `NOW#` gives the present state of a customer.
- The timeline, the invoices and the inbox have the time first in the sort key, so a query that goes backwards starts with the newest. The ID of a question starts with the time too, because it's a UUID of version 7.
- An event from Stripe only has Stripe's ID of the customer. The row with our ID is saved together with the customer, while an index would have it a moment later.
- The messages of a day are in ten partitions, because one only takes about 1,000 write units a second. `republish_messages` reads all ten between two times.
- A refund has the ID of its invoice, so there can only be one for each invoice.

## The index

A row is in the index `lists` while it has the fields `listed_in` and `listed_by`. A list is read backwards, so it starts with the newest row.

| List | `listed_in` | `listed_by` |
| --- | --- | --- |
| Customers | `CUSTOMERS` | `<time>#<customer>` |
| Failed events | `FAILED_EVENTS` | `<time>#<event>` |
| Questions and refunds that wait for a person | `REQUESTS` | `<time>#<customer>#<question>` |

The index has a copy of the fields in [`listed-values.json`](../infrastructure/modules/evergreen/listed-values.json), which is everything that the list of failed events shows. A visitor only gets the events with their own `customer_id`. The customers and the questions are then read from the table.

## Saved answers

`evergreen-staging-idempotency` belongs to Powertools for AWS Lambda. It keeps the answer to a request with an `Idempotency-Key` for 24 hours, so the same request gets the same answer again. The partition key `pk` is the name of the action with a hash of the sender and the key, and there's no sort key.
