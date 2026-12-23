# 58. gpt-oss-120b answers the questions

Accepted on 24 December 2026.

## Problem

Amazon Bedrock has many models, and the assistant needs one that is right, quick and cheap enough for a demo that anybody can use. The first plan was a small Claude model. On 23 December 2026, AWS only gave these accounts the newer ones after a talk with its sales team, and Claude Haiku 4.5 after a form about the company.

## Options

- Fill in the form for Claude Haiku 4.5
- Amazon's own Nova models
- The open models gpt-oss-20b and gpt-oss-120b, which OpenAI published and AWS runs itself

## Choice

The live site uses gpt-oss-120b. [The report](../evals.md) shows what each model got right with the same questions, how long it took and what it cost. gpt-oss-120b had the most right answers, and 1,000 of them cost about 40 cents.

It runs inside AWS like every other part of Evergreen, so there's no other company to sign up with and no key to keep safe. The function `assistant` may ask this one model and no other.

Another model from the report only needs its name and its permission in Terraform. The test questions then show if it's good enough.

## Downside

It sometimes loses a letter in the number of an invoice, so its answers need [the check](0059-every-answer-is-checked-against-the-facts.md). It also understands other languages better than it writes them, so every answer is in English.
