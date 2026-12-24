# What happened to an event or an account

Somebody asks why they can or can't use something, or an alert names an event. The page of the account at `/operator/customers/<account ID>` answers most of these questions. Its timeline has every change with the event behind it, and the emails, the invoices and the late payments are there too. The logs show the rest.

## 1. Search for the event

Open CloudWatch > Logs Insights > **Queries** and pick `evergreen-staging/One webhook`. Put the event's ID in, choose the time, and run it. The search looks through the logs of all functions, and each of them writes one line about the event:

| Function | Line | What it says |
| --- | --- | --- |
| `webhook` | `Stored and queued an event` | The event has arrived. `deliveries` counts how often Stripe has sent it |
| `processor` | `Handled an event` | `outcome` is `applied`, or the reason why nothing changed. `changed` lists what is different now, and `seconds` is the time since the event arrived |
| `publisher` | `Published a message` | The other functions were told |
| `notifier` | `Handled an email` | Which email was written. An event without an email has no line |
| `watcher` | `Looked for late payments` | Whether the workflow of a late payment started or went on. This only happens around a late payment |
| `collector` | `Tried the new card` | Whether a late invoice was paid with a new card |

Where the lines stop is where to look next:

| The last line is from | What to do |
| --- | --- |
| No function | The event never arrived or was refused. **Event deliveries** on the page of the endpoint in Stripe's Dashboard shows the answer that Stripe got |
| `webhook` | The event waits in the queue, or it's in [the dead-letter queue](dead-letter-queue.md) |
| `processor`, with the outcome `applied` | [The message wasn't published](unpublished-messages.md) |
| `publisher`, and an email is missing | [The email failed](failures.md) |

## 2. Search for the account

`evergreen-staging/One account` shows everything about one customer, including what they did on the page. The page of the account has both IDs that it asks for. The webhook only knows the one from Stripe, and most other functions only the one from Evergreen.

## 3. See how long each step took

Every line has a `xray_trace_id`. Open CloudWatch > X-Ray traces > **Traces** and search for it. The trace of the processor goes on through the event bus to the emails and the workflow, and it's linked with the one of the webhook. AWS keeps traces for 30 days and doesn't record all of them when there is a lot to do.
