# 56. Questions have a queue of their own

Accepted on 24 December 2026.

## Problem

An answer of the assistant usually takes one or two seconds, but it can take 25, and the model can be down. The API has to stay quick, and the billing must not wait for any of this.

## Options

- The API asks the model and keeps the request open
- The answer is streamed to the page word by word
- The API only saves the question, and a function of its own answers it

## Choice

The API saves the question, puts it into a FIFO queue and answers right away with a 202. The queue only has questions, and only the function `assistant` reads it, so a slow model holds back neither the API nor an event from Stripe. Two questions are answered at the same time at most, and one after the other for each customer.

The page looks for the answer every second. A question that waited for 30 seconds isn't started anymore, and after 60 seconds the page shows it as failed, also when the function crashed. A question without an answer can be sent to a person.

## Downside

The whole answer appears at once, two or three seconds after the question. When many visitors ask at the same moment, some of them wait for the others.
