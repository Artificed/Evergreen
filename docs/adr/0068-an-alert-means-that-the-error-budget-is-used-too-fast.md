# 68. An alert means that the error budget is used too fast

Accepted on 24 December 2026.

## Problem

A goal of 99.9% allows one bad webhook in a thousand. An alert for every error would ask for help when there's nothing to do. An alert when a month has missed its goal would come weeks too late.

## Options

- An alert for every error
- An alert when the last hour is below the goal
- An alert when errors use up what a month allows too fast

## Choice

Every objective on production has two alarms:

| Alarm | Looks at | Goes off at | What that means |
| --- | --- | --- | --- |
| Fast | The last hour | 14.4 times too fast | One hour used 2% of the errors that 30 days allow |
| Slow | The last 24 hours | 3 times too fast | One day used 10% of them |

The fast one has the numbers from Google's [SRE workbook](https://sre.google/workbook/alerting-on-slos/). The workbook lets the slow one look at 3 days, but then it would stay on for 3 days after a short outage and hide the next one.

Both need at least 3 errors. The site has few visitors, so a single error in an hour would already be more than 14 times too fast.

Staging has the same metrics without these alarms. Each of them reads two numbers, which costs $0.20 a month, and the other alarms already say when something on staging is broken.

## Downside

The fast alarm stays on for up to an hour after the problem is over. The workbook adds a second and shorter window for that, which would double the price. One or two errors never send an alert here, so a problem that only a few customers have is only visible in the numbers.
