# 19. A demo visitor is a Cognito user that the server logs in

Accepted on 22 December 2026.

## Problem

Anyone who opens the demo should have an account right away, without giving an email address or choosing a password. The operator needs a login too, and API Gateway has to be able to check both.

## Options

- Signing up with an email address and a password
- Cognito's guest access, which hands out AWS credentials and no token for our API
- Tokens that we sign ourselves
- A Cognito user for each visitor, which the server creates and logs in

## Choice

`POST /v1/demo/session` creates a Cognito user with the customer ID as its name and puts it in the group `guest`. It sets a long random password, logs in with it and forgets it, so the visitor only gets the tokens. The user has no email address or any other personal data. Operators are in the group `operator` of the same user pool.

Nobody can sign up by themselves, and every demo account ends after 24 hours.

## Downside

A visitor who loses the session can't get back into the account, because nobody knows its password. The access token also works on Cognito's own API, so a visitor could delete their own user there. Cognito is free for 10,000 users a month and costs $0.015 for each one after that, while the limit of 50 new accounts a day keeps an environment under 1,600.
