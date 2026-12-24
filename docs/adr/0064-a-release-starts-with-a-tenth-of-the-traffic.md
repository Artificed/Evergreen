# 64. A release starts with a tenth of the traffic

Accepted on 24 December 2026.

## Problem

A release can pass every test and still break with real requests. Then every customer has the problem until somebody notices it and brings the old release back.

## Options

For the way to the new release:

- All the traffic at once, and a person brings the old release back
- CodeDeploy, with 10% of the traffic for 5 minutes and then the rest

For what counts as broken:

- An alarm for each function on the errors that Lambda counts for its new version
- One alarm on the errors that the new release writes to the logs

## Choice

Every release is a new version of each function, next to the old one. Everything that starts a function uses its alias `live`, which still leads to the old version. The pipeline first starts each new version once without any traffic, which finds missing files and settings. CodeDeploy then moves 10% of the traffic and the rest after 5 minutes. All that time, [the canary](0065-a-canary-visits-like-a-customer.md) of the new release uses the site, so there are requests even when nobody visits it.

Every line of the logs has the release that wrote it, and a metric counts the errors of each release. One alarm watches the errors of the new one, and the first error brings all functions back together, so two releases never stay mixed. The errors of the old release don't count, because otherwise a broken release would stop the one that fixes it. The alarm also sees what Lambda doesn't count as an error, like a webhook that got a 500 as its answer. A problem that passes by itself, like Stripe being busy with a customer for a moment, is only a warning and doesn't stop a release.

The metric is a minute or two behind, so the pipeline looks at the alarm for two more minutes after the shift. If it goes off then, the pipeline brings the old versions back itself. When the canary fails or a function can't start to move, the pipeline doesn't wait for the alarm. It stops all functions at once, and each of them goes back to its old version.

A preview gets a new release at once, because nobody uses it while it changes.

## Downside

Only the code and the settings of the functions go back. The tables, queues and permissions stay as the new release needs them, so each release has to work together with the one before it. A release takes about 8 minutes longer in each environment. A function that uses too much memory is killed before it can log an error, so the alarm doesn't see that. CodeDeploy always asks for all alarms, so its role can read every alarm of the account. AWS lets a role stop either every deployment of an account or none, so the pipelines of staging and production can stop all of them. Those of previews can't, because they share an account with staging. CodeDeploy only accepts about one new deployment per second, so the last function starts to move a few seconds after the first one.
