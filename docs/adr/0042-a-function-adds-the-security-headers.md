# 42. A function adds the security headers

Accepted on 22 December 2026.

## Problem

Every page needs the same strict security headers in every environment, and the pipeline of a pull request must not be able to change the ones of production.

## Options

- One of CloudFront's own header policies, which has no Content Security Policy
- A header policy for each environment
- A function in CloudFront

## Choice

A function. A header policy has a random ID and no tags, so AWS can't tell which environment it belongs to, and a role that can change one can change all of them. A function has the environment in its name.

The headers are in `frontend/security-headers.json`. The local browser tests use the same file, and the smoke tests compare it with what CloudFront sends.

## Downside

CloudFront doesn't run the function when S3 answers with an error, so a missing file comes without the headers. The API adds its own.
