# 4. API Gateway gets its routes from the OpenAPI file

Accepted on 22 December 2026.

## Problem

Every route needs its own rate limit, and API Gateway can only do that for routes it knows about. The routes are written in FastAPI, so a second list in Terraform would get left behind.

## Options

- One catch-all route that sends everything to the Lambda
- A list of routes in Terraform
- Routes made from the OpenAPI file that FastAPI writes

## Choice

The build writes `openapi.json`, and Terraform creates one API Gateway route for each path and method in it, each with its own limit. API Gateway answers everything else with a 404, and the Lambda never starts.

## Downside

Terraform can't plan without a finished build. A route that is hidden from the OpenAPI file works locally but not on AWS.
