# 57. The assistant gets every fact at once and has two tools

Accepted on 24 December 2026.

## Problem

The assistant needs the plan, the invoices and the history of the customer who asks. If it has to look them up one by one, every step is another request to the model, which takes time, costs money and can be forgotten.

## Options

- One tool for each kind of data, like `list_invoices`
- All facts in the question, and tools only for what the assistant can do

## Choice

Python describes the account in plain sentences and sends that along with every question: the plan, the next payment, what happens after cancelling, the last 12 invoices with their lines, the last 12 events and the buttons that the page shows. Every amount and date is worked out before the model sees it. Most questions need one request with about 1,800 tokens.

There are two tools. `preview_change` shows the price of another plan with a button under the answer, and `request_refund` [asks a person for a refund](0060-a-person-decides-about-every-refund.md).

Neither tool has a field for the customer. The customer ID comes from the login token, and the backend adds it, so the assistant can't open another account, whatever a message says. The question and the facts are in tags of their own, and both lose their angle brackets first, so a question can't pretend to be a fact.

One question gets 4 requests to the model, 5 tool calls and 25 seconds at most, and one reply has at most 1,000 tokens. The last 3 questions of the customer go along, so "and how much was the last one?" works.

## Downside

The model reads all facts for a question that needs one of them. It doesn't know anything about older invoices, and it says so when it's asked.
