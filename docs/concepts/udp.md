---
title: "Build your own UDP datagrams in Python: shouting across a room"
description: "What UDP is, how it differs from TCP, and when fast fire-and-forget messages are the right choice."
---

# UDP

## Shouting Across a Room

TCP is like registered mail -- careful, tracked, guaranteed. But
sometimes you just want to **shout across the room**. It's fast,
but the other person might not hear you, and you won't know unless
they shout back.

**UDP** (User Datagram Protocol) is fire-and-forget:

- **Fast** -- no handshake, no tracking, no waiting for ACKs
- **Unreliable** -- packets might be lost, duplicated, or arrive out of order
- **Connectionless** -- just throw the data and hope it arrives

## When to Use UDP vs TCP

| | TCP | UDP |
|---|---|---|
| **Like** | Registered mail | Shouting |
| **Reliable?** | Yes | No |
| **Fast?** | Slower (overhead) | Very fast |
| **Use for** | Web pages, files, email | Video calls, games, DNS |

Video calls use UDP because a dropped frame is better than a delayed
one. Web pages use TCP because you need every byte of the HTML.

## UDP in PyNet

```python
from pynet.udp import create_datagram

dg = create_datagram("Hello!", dest_port=9000, source_port=5000)
print(dg.data)       # Hello!
print(dg.dest_port)  # 9000
```

A **datagram** is one self-contained UDP message, like a single shout.
This is a simulation: `create_datagram` builds the message but doesn't
send it anywhere.

## What We Test

- A datagram keeps its source port, destination port and data, and
  can't be changed afterwards.
- Two datagrams with the same fields are equal.
- The source port defaults to 0, and empty data is allowed.

## What's Next

With HTTP the client asks and the server answers, one question at a
time. What if both sides want to keep talking? Head to
[WebSocket](websocket.md).
