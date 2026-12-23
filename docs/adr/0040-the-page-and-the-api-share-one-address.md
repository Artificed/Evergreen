# 40. The page and the API share one address

Accepted on 22 December 2026.

## Problem

The browser only sends the session cookie of [decision 20](0020-the-refresh-token-is-in-a-cookie.md) when the page and the API are on the same site, and each address of CloudFront and API Gateway counts as a site of its own.

## Options

- A domain with one subdomain for the page and one for the API, which costs money every year
- Two addresses, with CORS and a cookie that also works between sites
- One address in CloudFront for both

## Choice

CloudFront sends `/v1/*` to API Gateway and everything else to the page. The browser only talks to one address, so there is no CORS, the cookie stays strict, and the Content Security Policy doesn't allow any other address. CloudFront never caches an answer of the API.

API Gateway then sees the address of CloudFront instead of the visitor's. The limit on demo accounts needs the real one, so a function in CloudFront writes it into a header. It overwrites whatever a visitor puts there.

CloudFront keeps its connections to API Gateway open for 60 seconds, which is longer than the page waits between two requests.

Stripe still sends its webhooks straight to API Gateway.

## Downside

A request that needs a new connection between CloudFront and API Gateway takes about 750 ms from Indonesia. On an open one it's 277 ms, the same as without CloudFront, measured on 22 December 2026 as the median of 40 requests.

CloudFront's own addresses also accept old TLS versions, and only a domain of our own could change that.
