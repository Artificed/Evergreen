# 63. Pull requests ask the test questions

Accepted on 24 December 2026.

## Problem

One changed word in the prompt can make other answers worse, and a test with a made-up model can't notice that.

## Options

- Somebody asks the test questions by hand before a release
- Every pull request asks them
- Only the pull requests that can change an answer ask them

## Choice

A pull request that changes the prompt, the tools, the model, the billing rules or the test questions asks the real model all of them. The check fails when more than 5% of the normal answers are wrong or when one attack gets through. Python grades the answers: each question has a list of what the answer has to say, what it must never say, and which tool belongs to it.

The page shows visitors some examples to click on. A test makes sure that every one of them is a test question too.

GitHub logs in to AWS with a role that may only ask this one model. A run costs about 3 cents and is over in less than a minute.

## Downside

The same question can get a different answer the next time, so a few wrong ones have to be allowed. A list of words can't tell a clumsy answer from a good one, so somebody still has to read the answers after a bigger change. Pull requests from forks can't log in, so they don't run this check.
