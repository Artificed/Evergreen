# 20. The access token stays in memory and the refresh token is in a cookie

Accepted on 22 December 2026.

## Problem

The page only keeps the access token in memory, so a reload loses it. The visitor would have to start a new demo account each time.

## Options

- Keep the access token in the browser's storage, where every script on the page can read it
- Put the access token in a cookie
- Keep the access token in memory and get a new one with a refresh token from a cookie

## Choice

The refresh token is in a cookie that scripts can't read. The browser only sends it to `/v1/session`, and never when the request comes from another site. `POST /v1/session/refresh` exchanges it for an access token that lasts an hour.

Cognito hands out a new refresh token each time, and the old one stops working after 60 seconds. The session still ends 24 hours after the first login, at the same time as the demo account.

## Downside

The browser only sends the cookie when the page and the API are on the same site, so CloudFront will have to serve both. An access token can't be taken back before its hour is over, but every route refuses it as soon as the demo account has ended.
