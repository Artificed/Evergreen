# Errors

Every error of the API is a JSON object in the format of [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457), with the content type `application/problem+json`. The `type` links to a part of this page, and the `request_id` is the ID to search for in the logs.

```json
{
  "type": "https://github.com/Artificed/Evergreen/blob/main/docs/errors.md#same-plan",
  "title": "The customer already has this plan",
  "status": 409,
  "detail": "Choose another plan or another number of seats.",
  "request_id": "V2VbqhfKoAMEPcQ="
}
```

API Gateway answers some requests before they reach the API's code, and those answers only have a `message`. It sends a 401 when the access token is missing, wrong or too old, a 403 for another kind of token, a 404 for an address without a route, and a 429 when there are too many requests at the same time.

## account-gone

The demo account ended after 24 hours, or it never existed.

## already-subscribed

`POST /v1/checkout` only works for a customer without a subscription.

## billing-unavailable

Stripe didn't answer in time, it was still busy with the same customer, or this environment has no Stripe key yet. A plan change is never charged twice when it's sent again, but `POST /v1/demo/time` moves the clock once more, even with the same `Idempotency-Key`.

## change-in-progress

A checkout, a plan change or its price, a cancellation, the decision about a refund, the start of the customer portal or a demo control of the same customer is still running.

## clock-moving

Stripe refuses every change while the customer's test clock is moving, and a long jump can take two minutes.

## customer-not-found

The ID is wrong, the demo account has ended, or this account may not see the customer.

## demo-limit

There can be 50 new demo accounts a day for everyone.

## experiment-limit

A demo account can start 20 experiments with `POST /v1/demo/resend`, `/shuffle` and `/crash`.

## experiment-running

The last experiment isn't finished yet. After 10 minutes it counts as over.

## invalid-request

`errors` has the name of each wrong field and what is wrong with it.

## key-reused

The same `Idempotency-Key` came with another request in the last 24 hours.

## login-failed

An operator has 10 minutes to log in, and the code from the login page works once.

## login-needed

The request has no access token, or it has an ID token instead.

## no-events

Stripe hasn't sent an event for this customer in the last month of the customer's clock.

## no-subscription

The customer never had a subscription, or it has ended.

## not-allowed

The account's role can't use this route, the operator didn't log in with a second factor, or the customer has no test clock for the demo controls.

## not-found

The API has no route with this address.

## payment-due

Stripe charges a new month about an hour after it started. A change in that hour would give credit for a month that nobody has paid yet.

## payment-overdue

The plan can only change after the payment, and `POST /v1/demo/fail-payment` doesn't work before that either.

## preview-gone

The preview is older than 15 minutes, or its ID is wrong.

## preview-outdated

The subscription changed after the preview was made, or the customer's test clock moved.

## question-answered

Somebody answered the question already, or the customer never sent it to a person.

## question-limit

A demo account can ask the assistant 10 questions.

## question-not-found

The ID is wrong, or the question belongs to another customer.

## question-waiting

Only one question at a time gets answered, which takes a few seconds and never more than a minute.

## redrive-running

SQS only runs one redrive of a dead-letter queue at a time.

## refund-decided

The refund was approved or rejected before, and a decision can't be changed.

## refund-not-found

An operator can only decide about a refund that the customer asked the assistant for.

## refund-too-much

After the request, the customer moved to a smaller plan and got a part of this payment as credit. Approving the refund would give that part back twice.

## request-in-progress

Two requests with the same `Idempotency-Key` came at the same time.

## same-plan

The plan and the number of seats are the ones that the customer already has.

## server-error

The API has a bug, or Stripe refused its request. The logs have the details under the `request_id`.

## session-over

The refresh cookie is missing or too old. An operator logs in again with `POST /v1/session/operator/start`.

## set-to-cancel

The plan can't change after a cancellation, and there is no next payment that could fail.

## visitor-limit

There can be 10 new demo accounts a day from the same address, and with IPv6 all addresses of a /48 network count as one.

## wrong-address

The request went straight to API Gateway and not through CloudFront.
