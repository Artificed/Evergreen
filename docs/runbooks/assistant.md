# The assistant doesn't answer

| Alarm | What it means |
| --- | --- |
| `evergreen-<environment>-assistant-failures` | 3 questions within an hour got no answer, for example because the model at Amazon Bedrock is down |
| `evergreen-<environment>-assistant-budget` | The assistant has used 80% of the money for one day |
| `evergreen-<environment>-questions-dead-letters` | The function `assistant` has crashed 3 times with the same question |

A customer without an answer reads that the assistant couldn't answer, and can send the question to a person. The billing works without the assistant, because questions have [their own queue and function](../adr/0056-questions-have-a-queue-of-their-own.md). Questions that customers send to a person are on the operator page of the environment, at `/operator`.

## 1. Find out why

Open CloudWatch Logs Insights and pick the log group `/aws/lambda/evergreen-staging-assistant`. This counts how the questions of the chosen time ended:

```text
filter message = "Handled a question"
| stats count() as questions by ending, error
```

| `ending` | What it means |
| --- | --- |
| `answered` | The customer got an answer |
| `blocked` | [The attack check](../adr/0062-the-attack-check-is-only-a-first-filter.md) stopped the question |
| `failed` | There was no answer, and `error` says why |
| `too_late` | The question had waited for more than 30 seconds, or it was over before the answer was ready |
| `repeat`, `gone` | The question already had an answer, or the demo account has expired |

| `error` | What it means |
| --- | --- |
| `ServiceUnavailableException`, `InternalServerException`, `ModelErrorException`, `ModelTimeoutException`, `ReadTimeoutError`, `ConnectTimeoutError` | Bedrock or the model is down or too slow |
| `ThrottlingException` | There were more requests than AWS allows this account |
| `AccessDeniedException`, `ResourceNotFoundException` | The function has lost the permission for the model, or AWS doesn't offer the model anymore |
| `ValidationException` | Bedrock doesn't accept the request, for example after a change of the prompt or a tool |
| `wrong_answer` | The second try had a mistake too. `rejected` on the question's row in the table lists what was wrong |
| `too_many_calls`, `out_of_time` | The model kept using tools, or took more than 25 seconds |

When there are no lines like this, search for errors with `filter level = "ERROR"`. A question that crashed the function has its ID in `question_id`.

When the money for the day is used up, nothing is broken. It's [$0.20 for everybody together](../adr/0061-the-money-for-an-answer-is-set-aside-first.md), and the next day starts at midnight UTC. This shows who used it:

```text
filter message = "Handled a question"
| stats sum(micro_dollars) / 1000000 as dollars, count() as questions by customer
| sort dollars desc
```

## 2. When Bedrock is down

The [AWS Health Dashboard](https://health.aws.amazon.com/health/status) shows if Bedrock has a problem in `us-east-1`. This asks the model without Evergreen in between:

```sh
aws bedrock-runtime converse --region us-east-1 --model-id openai.gpt-oss-120b-1:0 \
  --messages '[{"role": "user", "content": [{"text": "Say hello."}]}]' --query output.message.content
```

There's nothing to repair in Evergreen then, and the next question after the problem gets an answer again. When only this model is gone for a longer time, [the report](../evals.md) shows which other one can take over. Its name and permission are in `infrastructure/modules/evergreen/assistant.tf` and `infrastructure/bootstrap`.

## 3. Turn the assistant off

This stops all answers at once, for example when the assistant says something wrong. Every question is then shown as failed after a minute and can go to a person.

```sh
source=$(aws lambda list-event-source-mappings --function-name evergreen-staging-assistant:live \
  --query 'EventSourceMappings[0].UUID' --output text)
aws lambda update-event-source-mapping --uuid "$source" --no-enabled
```

`--enabled` turns it on again, and so does the next deployment. It skips the questions that have waited too long in the meantime.

## 4. Empty the dead-letter queue

These questions are too old for an answer, so they don't go back. Fix the cause and then delete them:

```sh
name=evergreen-staging-questions-dead-letters.fifo
queue=$(aws sqs get-queue-url --queue-name "$name" --query QueueUrl --output text)
aws sqs purge-queue --queue-url "$queue"
```

The alarm turns off by itself when the queue is empty.
