# 21. A route needs a login unless the OpenAPI file opens it

Accepted on 22 December 2026.

## Problem

A route without a login check would show a customer's data to everybody, and the check is easy to forget on a new route.

## Options

- Check the token in FastAPI
- Check it in API Gateway, with a list of the open routes in Terraform
- Check it in API Gateway on every route that the OpenAPI file doesn't open

## Choice

An open route has `security: []` in the OpenAPI file. Terraform puts the check on all the others, including a route that says nothing about a login. API Gateway checks the signature of the token, who made it, which client it's for, when it ends and its scope. Our code doesn't start without a good token.

FastAPI then checks that it is an access token and that the user is in the right group. The customer ID is the user's name in the token, and no route takes it from anywhere else.

One test sends requests to every route in the OpenAPI file as one customer, with the IDs, keys and cursors of another one. A new route fails it until somebody adds it to that test.

## Downside

API Gateway answers with its own errors, so a 401 from there doesn't have the format of [the other errors](../errors.md). There is no API Gateway or Cognito in `docker compose up api`, so only `/v1/hello` works there.
