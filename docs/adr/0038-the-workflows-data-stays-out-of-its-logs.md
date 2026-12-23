# 38. The workflow's data is encrypted with our key and stays out of its logs

Accepted on 22 December 2026.

## Problem

A running workflow knows the customer, the invoice and the token that ends its wait. Step Functions shows all of it in the console and can also copy it into its logs.

## Options

- AWS's own key, and no logs
- Our key, and logs with the data of every step
- Our key, and logs without the data

## Choice

Our key encrypts the data, so somebody who may only look at Step Functions sees the steps but not what is in them. The logs have every step with its time and how it ended. The functions write the customer and the invoice into their own logs, so a search for one customer still finds every step.

## Downside

When a workflow fails, AWS's message about it has no reason in it, and the reason has to be looked up in the logs of the function. A running workflow also fails when the key is turned off. The workflow's role may change where the whole account sends its logs, because AWS doesn't accept a smaller permission for that.
