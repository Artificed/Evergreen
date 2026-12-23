# 32. A wait ends on the customer's own clock

Accepted on 22 December 2026.

## Problem

The workflow has to wait until day 3 and day 7. For a demo customer those days come when the test clock moves, which can be a few seconds later, and for everybody else they come in real time. The payment can also succeed at any moment in between.

## Options

- A wait with a fixed time
- Look at the customer every few minutes
- Hand out a task token, and let whoever notices the end of the wait send it back

## Choice

Each waiting step hands out a task token. The function `timer` saves it in the table, and the function `watcher`, which hears about every change of a late customer on the event bus, sends it back when the day has come, the invoice is paid or the subscription ended. A test clock reports its new time like any other change, so a jump over both days ends both waits one after the other. For a customer without a test clock, the timer also makes a schedule in EventBridge Scheduler that starts the watcher on the right day.

A payment can arrive while the timer is still busy, and so can the day itself. The timer therefore saves the token first and looks at the customer and the clock after that, while the watcher reads the tokens first and then the other two, so at least one of them notices it. When both do, Step Functions refuses the second one.

Every wait also has a limit, which is an hour after the end of a demo account and an hour after the day of the step for everybody else. The workflow then goes on without the token, and the next step looks at the customer as usual.

## Downside

Two functions and a row in the table do what a single wait could do if every customer lived in real time. The demo only has customers with a test clock, so the schedules were only tested against a local copy of AWS.
