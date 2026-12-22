# 16. A Lambda sends the saved messages to a classic event bus

Accepted on 22 December 2026.

## Problem

Every change is saved in one transaction with a message about it. Something has to take that message from the table's stream and send it to an event bus, where the emails and the late payment workflow will listen. EventBridge has two kinds of custom buses since September 2026, a classic one and a new one.

## Options

For the way from the table to the bus:

- EventBridge Pipes
- A Lambda that the stream starts
- A job that looks for new messages every minute

For the bus:

- A classic bus
- A new bus, which can keep the order and drop repeats

## Choice

A small Lambda, the publisher. Pipes would need no code, but AWS only makes reading a stream free for Lambda. Every other reader pays $0.02 per 100,000 reads after the first 2.5 million a month. Pipes reads each shard 4 times a second, and a new table should have 4 shards. That comes to about 42 million reads or $8 a month for each environment, even when nothing happens. It was worked out from AWS's documentation and not measured.

The stream only starts the publisher for messages, with up to 10 at a time. When the bus refuses one, Lambda tries again from that message. After an hour it gives up, puts the message's position in a dead-letter queue and goes on with the next ones. That sets off an alert. The message itself stays in the table for 30 days, and `backend/scripts/publish_again.py` sends it again.

The bus is a classic one, because Terraform can create the new kind but not its listeners yet.

## Downside

The publisher is one more function to look after. All messages of a day are in one shard, so a message that can't be sent holds up the others for up to an hour. A classic bus doesn't keep the order and can deliver twice, and the publisher sends some messages twice after a failure. Every listener has to check the version and the ID of a message.
