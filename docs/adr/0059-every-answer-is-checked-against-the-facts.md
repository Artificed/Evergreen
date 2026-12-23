# 59. Every answer is checked against the facts

Accepted on 24 December 2026.

## Problem

A model can write a wrong amount or promise a refund that nobody approved, and it sounds just as sure as before. A prompt that asks it to be careful helps, but it doesn't prove anything.

## Options

- Rely on the prompt
- Let a second model judge the answer
- Compare the answer with the facts in Python

## Choice

Python reads every number, date, invoice number and name of a button in an answer. Each of them has to be in the facts, in the rules or in the result of a tool, and a price has to belong to the plan it's written next to. It also refuses an answer that says that something happened when it didn't, like a refund or a cancelled plan, and one with a link, an ID or another language in it.

The model then hears what is wrong and gets one more try. If that is wrong too, the customer sees that there is no answer, and can send the question to a person. In the test questions 6% of the answers needed the second try. Once it had written `ASPN3QM-0003` for the invoice `ASPEN3QM-0003`.

## Downside

The check knows numbers and a few kinds of sentences, but not what a sentence means. An answer can still explain the right numbers badly or name one next to the wrong invoice, and only [the test questions](0063-pull-requests-ask-the-test-questions.md) would show it. A right answer can be refused too, for example when it repeats a wrong amount from the question.
