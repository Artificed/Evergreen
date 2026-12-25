# Database

Everything about billing is in one DynamoDB table for each environment, like `evergreen-staging-app`. A second one has [the saved answers](#saved-answers) of the API.

## Rows

`pk` is the partition key and `sk` the sort key. All rows of a customer have the `pk` `CUSTOMER#<customer>`:

| `sk` | What it is |
| --- | --- |
| `NOW#PROFILE` | The customer, with the IDs at Stripe |
| `NOW#SUBSCRIPTION`, `NOW#ACCESS` | The subscription and what it allows |
| `NOW#CARD`, `NOW#MOVE`, `NOW#EXPERIMENT`, `NOW#ASSISTANT` | The state of the demo: the card that will fail, where the test clock is moving, the last experiment and the number of questions |
| `TIMELINE#<time>#<event>` | An entry in the timeline |
| `INVOICE#<time>#<invoice>` | An invoice |
| `INBOX#<time>#<event>` | An email in the inbox |
| `DONE#<event>` | Something Evergreen did itself, like an email |
| `QUESTION#<question>` | A question to the assistant and its answer |
| `REFUND#<invoice>` | A refund |

The other rows:

| `pk` | `sk` | What it is | Kept |
| --- | --- | --- | --- |
| `STRIPE#<ID at Stripe>` | `STRIPE` | Our ID for a customer or a test clock at Stripe | 3 days longer than the account |
| `EVENT#<event>` | `EVENT` | An event from Stripe | 30 days |
| `OUTBOX#<day>#<part>` | `<time>#<event>` | A message for EventBridge | With the account, at most 30 days |
| `WAIT#<customer>` | `<invoice>` | A late payment that waits for its next day | With the account, at most 30 days |
| `CHANGE#<customer>` | `LOCK` | The lock while a request changes something at Stripe | 1 minute |
| `CHANGE#<customer>` | `PREVIEW#<preview>` | The price of a plan change | 15 minutes |
| `LIMIT#DEMO#<day>` | `EVERYONE` or `VISITOR#<hash>` | The number of new demo accounts | 2 days |
| `LIMIT#ASSISTANT#<day>` | `EVERYONE` | The cost of the assistant | 32 days |
| `HEALTH` | `LATEST` | The SLOs and alarms on the health page | Until the next check |
| `RECONCILIATION` | `<time>` | The result of a comparison with Stripe | 30 days |
| `CANARY` | `ACCOUNT` | The demo account of the canary | With the account |

Every change of an account is one transaction with the subscription, the access, an entry in the timeline and a message. It only goes through while the customer still has the version number that was read before.

A demo account ends after 24 hours, with a TTL on its rows in `expires_at`. DynamoDB can take a few days to delete them, so the code checks the time too when it reads them.

## Keys

- One query for the rows that start with `NOW#` gives the present state of a customer.
- The timeline, the invoices and the inbox have the time first in the sort key, and a query that goes backwards starts with the newest. The ID of a question is a UUID of version 7, which starts with the time too.
- An event from Stripe only has Stripe's ID of the customer. The `STRIPE#` row with our ID is saved together with the customer, because an index is only eventually consistent.
- The messages of a day are in ten partitions, because one only takes about 1,000 write units a second.
- There can only be one refund for each invoice.
- The role of each function only allows the partition keys that it needs, with the condition `dynamodb:LeadingKeys`.

## The index

The global secondary index `lists` has every row with `listed_in` and `listed_by`. Lists start with the newest row.

| List | `listed_in` | `listed_by` |
| --- | --- | --- |
| Customers | `CUSTOMERS` | `<time>#<customer>` |
| Failed events | `FAILED_EVENTS` | `<time>#<event>` |
| Questions and refunds that wait for a person | `REQUESTS` | `<time>#<customer>#<question>` |

It has a copy of the fields in [`listed-values.json`](../infrastructure/modules/evergreen/listed-values.json), which is everything that the list of failed events shows. The customers and the questions are read from the table after that.

## Saved answers

`evergreen-staging-idempotency` belongs to Powertools for AWS Lambda. It keeps the answer to a request with an `Idempotency-Key` for 24 hours. The partition key `pk` is the name of the action with a hash of the sender and the key, and there's no sort key.
