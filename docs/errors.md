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

Status 410. The demo account ended after 24 hours, or it never existed. `POST /v1/demo/session` starts a new one.

## already-subscribed

Status 409. The customer already has a subscription, so there is no second checkout. The plan changes with `POST /v1/subscription/preview` and `POST /v1/subscription/change`.

## billing-unavailable

Status 503. Stripe didn't answer in time, it was still busy with the same customer, or this environment has no Stripe key yet. The request may have worked anyway, so the client should look at `GET /v1/me` before sending it again. A plan change is never charged twice, but `POST /v1/demo/time` moves the clock once more, even with the same `Idempotency-Key`.

## change-in-progress

Status 409. A checkout, the price of a change, a plan change, a cancellation, the decision about a refund, the start of the customer portal or one of the demo controls of the same customer is still running. After it finishes, the customer should look at the plan again before trying once more.

## clock-moving

Status 409. The customer's test clock is still moving, which takes a few seconds and up to two minutes for a long jump, and Stripe refuses every change in that time. `GET /v1/me` has the target in `moving_to` until the clock has arrived, and then the same request works.

## customer-not-found

Status 404. There is no customer with this ID, or this account may not see it. A demo account also ends after 24 hours. `GET /v1/admin/customers` lists all customers that the account may see.

## demo-limit

Status 429. There can be 50 new demo accounts a day for everyone. The day ends at midnight UTC.

## experiment-limit

Status 429. The demo account has already started 20 experiments with `POST /v1/demo/resend`, `/shuffle` and `/crash`. `POST /v1/demo/session` starts a new account.

## experiment-running

Status 409. The last experiment of the same customer isn't finished yet. `GET /v1/me` has it in `experiment`, with how many events were sent and how many of them are handled. An experiment that didn't finish after 10 minutes is over as well.

## invalid-request

Status 422. The list in `errors` has the name of each wrong field and what is wrong with it.

## key-reused

Status 422. The `Idempotency-Key` was sent before with another request. Every new request needs a new key.

## login-failed

Status 401. The login of an operator couldn't be finished. It has to come back within 10 minutes to the browser that started it, and the code from the login page works once. `POST /v1/session/operator/start` starts another one.

## login-needed

Status 401. The request has no access token. On AWS, API Gateway answers first, so this comes from a local API.

## no-events

Status 409. Stripe hasn't sent an event for this customer in the last month of the customer's clock, so there is nothing to send again. The first ones come after `POST /v1/checkout`.

## no-subscription

Status 409. The customer has no subscription that can be changed, cancelled or renewed. `POST /v1/checkout` starts one.

## not-allowed

Status 403. The account is logged in, but its role can't use this route. An operator also needs to have used a second factor. The demo controls also need a customer with a test clock.

## not-found

Status 404. There is no route with this address. On AWS, API Gateway answers first here too.

## payment-due

Status 409. Stripe charges a new month about an hour after it started, and the plan can't change in that hour. A change would give credit for a month that nobody has paid yet.

## payment-overdue

Status 409. The last payment failed. The plan can only change after it is paid, and `POST /v1/demo/fail-payment` doesn't work before that either. The customer can choose another card on the page from `POST /v1/portal`.

## preview-gone

Status 409. The preview is older than 15 minutes, or it doesn't exist.

## preview-outdated

Status 409. The subscription changed after the preview was made, or the customer's test clock moved. The price could be different now, so it needs a new preview.

## question-answered

Status 409. The question doesn't wait for a person. Somebody answered it already, or the customer never sent it to a person. `GET /v1/admin/requests` lists what still waits.

## question-limit

Status 429. A demo account can ask the assistant 10 questions, and this one has used them all. `POST /v1/demo/session` starts a new account.

## question-not-found

Status 404. The customer has no question with this ID. `GET /v1/assistant/questions` lists all of them.

## question-waiting

Status 409. The last question still waits for its answer, which takes a few seconds and never more than a minute. Only one question at a time gets answered, and a question can go to a person after that.

## redrive-running

Status 409. The failed events are already on their way back to the queue, and AWS only allows one move at a time. `GET /v1/admin/dead-letters` shows how far it is under `last_move`.

## refund-decided

Status 409. Somebody already approved or rejected this refund, and a decision can't be changed.

## refund-not-found

Status 404. The customer didn't ask for a refund of this invoice. `GET /v1/admin/requests` lists the refunds that wait for a decision.

## refund-too-much

Status 409. After the request, the customer moved to a smaller plan and got a part of this payment as credit. Approving it would give that part back twice, so the request can only be rejected.

## request-in-progress

Status 409. The first request with this `Idempotency-Key` is still running. Sending it again a moment later gives the same answer as the first one.

## same-plan

Status 409. The customer already has this plan with this number of seats.

## server-error

Status 500. Something went wrong in the API, or Stripe refused its request. The logs have the details under the request ID.

## session-over

Status 401. The refresh cookie is missing or too old, or the login of the demo account was changed or deleted. `POST /v1/demo/session` with a new key starts a new demo account, and `POST /v1/session/operator/start` the next login of an operator.

## set-to-cancel

Status 409. The subscription ends at the end of the period, so its plan can't change and there is no next payment. `POST /v1/subscription/resume` undoes the cancellation.

## visitor-limit

Status 429. There can be 10 new demo accounts a day from the same address. With IPv6, all addresses of a /48 network count as one. The day ends at midnight UTC.

## wrong-address

Status 403. The request went straight to API Gateway. The API only answers requests that come through the site, at the address of the page and with the same path.
