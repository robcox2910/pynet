---
title: "Build your own ping in Python: knocking on the door"
description: "How ping checks that a computer is reachable with ICMP echo requests and replies, and what round-trip time means."
---

# Ping (ICMP)

## Knocking on the Door

Before you start a long conversation, you might knock on the door
first: "Are you there?" If someone answers, great -- you know they're
home. If not, something's wrong.

**Ping** does exactly this for computers. It sends a tiny "are you
there?" message and waits for a reply. If the reply comes back, the
server is alive. The time it takes to get there and back is the
**round-trip time** (RTT), and it's a good measure of **latency**: how
long the network makes you wait.

```
You:    "Ping! Are you there?" ──────►  Server
You:    ◄────── "Pong! I'm here!"      Server
        Round-trip time: 12ms
```

## ICMP: The Protocol Behind Ping

Ping uses **ICMP** (Internet Control Message Protocol). An ICMP
echo request contains:

- **Type**: 8 (echo request) or 0 (echo reply)
- **Code**: 0
- **Checksum**: a number worked out from the message, so the receiver
  can spot if it got damaged on the way
- **Identifier**: Which ping session this belongs to
- **Sequence**: Which ping in the series (1st, 2nd, 3rd...)

## Ping in PyNet

```python
from pynet.ping import PingMessage

# Create a ping request
request = PingMessage.echo_request(sequence=1)
print(request.msg_type)  # 8 (echo request)
print(request.sequence)  # 1

# Create a ping reply
reply = PingMessage.echo_reply(sequence=1, rtt_ms=12.5)
print(reply.msg_type)  # 0 (echo reply)
print(reply.rtt_ms)    # 12.5
```

This is a simulation: PyNet's `PingMessage` holds the type, sequence
number and round-trip time, but doesn't send real ICMP packets.
(Sending those often needs special permission from the operating
system.)

## What We Test

- Echo requests have type 8.
- Echo replies have type 0.
- A reply carries the same sequence number as its request.
- A reply records the round-trip time; a request has none.

## What's Next

We've been sending text. But what about binary data like images?
Head to [Base64](base64.md).
