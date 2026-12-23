# 48. Everything is shown on the day it happened

Accepted on 23 December 2026.

## Problem

A visitor skips a whole month in a few seconds. Stripe's events about that month arrive one after another, while the test clock is already further. So an event is often handled days after the thing it tells about, like the end of a trial or a payment that failed.

## Options

- Show the real time at which an event arrived
- Show the time on the customer's clock at which it was handled
- Show the day that the event is about

## Choice

The page shows the day that the event is about. It takes that day from the saved state, like the end of the trial or the day of the unpaid invoice, and uses the time on the customer's clock when there is no such date. The list of events and the chart with the days are both sorted by it. For two events of the same moment, the one with the higher version is newer.

## Downside

The order on the page can be different from the order in which the events were handled. The API has both, because every entry has a version that goes up by one.
