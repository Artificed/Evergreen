# 53. Operators log in on Cognito's page with a second factor

Accepted on 23 December 2026.

## Problem

An operator sees every customer and can send failed events back, so a stolen password must not be enough to become one. There's no login form yet, because a demo account logs its visitor in by itself. Visitors and operators also share some routes.

## Options

- A login form on the page that hands the password to Cognito
- Cognito's login page, with everybody in one user pool
- Cognito's login page, with a second user pool for operators that always demands a second factor

## Choice

Everybody is in one user pool, and operators log in on [Cognito's login page](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-managed-login.html) with a password and a code from an authenticator app. Evergreen never sees either of them.

That page sends the browser back with a code that works once. The API trades it for the tokens, gives the page an access token for 15 minutes and keeps the refresh token in a cookie that scripts can't read. After 8 hours the operator logs in again. A login only works in the browser that started it, because the API also needs the secret from that browser's cookie (PKCE) for the trade.

The access token of an operator has its own scope. API Gateway asks for that scope on the route that sends events back, and FastAPI checks the role on every route. The login also asks for the scope `openid`, because Cognito leaves the role out of the token without it.

Cognito remembers a login for an hour with [a cookie of its own](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-managed-login.html). Logging out therefore ends the refresh token and then sends the browser through [Cognito's logout page](https://docs.aws.amazon.com/cognito/latest/developerguide/logout-endpoint.html), which removes that cookie. Every login asks for the password and the code again, even while the cookie is still there. A logout counts in every tab, and a new token can't arrive after it, because the tabs renew and end a login [one at a time](https://developer.mozilla.org/en-US/docs/Web/API/Web_Locks_API).

A user pool can't demand a second factor from one group only, so two things make sure of it. `create-operator` gives somebody the role after their authenticator app has worked, and the API only accepts the role from a token that [names the second factor](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-step-up-authentication.html). Cognito can also be asked for it in the address of the login page (`acr_values`), but only when the client allows `ALLOW_USER_AUTH`, and then anyone who knows the ID of the client could log in without that page.

## Downside

Cognito only [adds this to its tokens little by little](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-step-up-authentication.html), and operators can't log in as long as a user pool doesn't have it. A second user pool wouldn't need it, but [a route has one authorizer](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html) and an authorizer knows one user pool, so every shared route would exist twice.

The login page has Evergreen's name and colors but not its font, because Cognito doesn't offer a choice. An access token keeps working for up to 15 minutes after logging out.
