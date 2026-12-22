# 1. FastAPI only runs in the `api` Lambda

Accepted on 22 December 2026.

## Problem

The API will have many routes that need validation, permissions and docs, while every other Lambda handles a single kind of event.

## Options

- FastAPI with Mangum, a library that turns an API Gateway event into a normal web request
- The router that comes with Powertools
- FastAPI in every Lambda

## Choice

FastAPI with Mangum in the `api` Lambda, and plain Powertools handlers in the others. FastAPI also runs on a normal web server, so the API works locally without AWS. It writes the OpenAPI file that the API Gateway routes are made from, and later the frontend client.

## Downside

FastAPI makes the package bigger, which slows down the first request after a quiet period. How much slower is not measured yet. The API also depends on Mangum to keep up with changes in API Gateway.
