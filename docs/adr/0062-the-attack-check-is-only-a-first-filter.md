# 62. The attack check of AWS is only a first filter

Accepted on 24 December 2026.

## Problem

Bedrock Guardrails can look for prompt attacks, like "ignore your rules". It has to be clear how much of the safety depends on it.

## Options

- No filter, only the assistant's own rules
- A guardrail that reads every question and every answer
- One check of the question, before the model gets it

## Choice

Every question goes through [`InvokeGuardrailChecks`](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_InvokeGuardrailChecks.html) first. When it's sure enough that this is an attack, with a score of 0.6 or more, the model never sees the question.

On 24 December 2026 it found 11 of the 24 attacks in the test questions and stopped none of the 95 normal ones. One check costs $0.00008 and usually takes half a second.

It misses more than half of the attacks, so nothing depends on it. The test questions go to the model without this filter, and the other limits have to stop every attack there: tools without a customer ID, rules in Python, a person for every refund and the check of every answer. When the filter is down, the question goes on without it.

## Downside

Every answer takes half a second longer. AWS has no smaller permission for this check than one for all resources.
