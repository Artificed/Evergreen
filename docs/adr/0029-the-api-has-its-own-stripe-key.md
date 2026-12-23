# 29. The API has its own Stripe key

Accepted on 22 December 2026.

## Problem

The processor's Stripe key can only read. The API has to create customers, open checkouts and change subscriptions, and the daily cleanup has to delete test clocks.

## Options

- Give the processor's key more permissions
- A key for each function
- A second key, for the API and the cleanup

## Choice

The API and the cleanup share a second key that can write, and the processor keeps the one that can only read. Each key has its own place in SSM, and a function can only read the one it needs. Until the second key is saved, the routes that need Stripe answer with a 503 and everything else works.

[Setup](../setup.md#3-stripe) lists the permissions. Two of them are for the late payment workflow, so nobody has to change the key for it.

## Downside

The cleanup can do more than it needs. Stripe has no API for restricted keys, so somebody has to make one more key by hand for each sandbox.
