---
title: "Build your own TCP simulation in Python: registered mail"
description: "How TCP makes delivery reliable: numbered packets, the three-way handshake and acknowledgements, simulated in plain Python."
---

# TCP

## Registered Mail

When you send registered mail, the post office:
1. Numbers each package
2. Gets a signature confirming delivery
3. Re-sends anything that gets lost

**TCP** (Transmission Control Protocol) does the same for data:

- **Reliable** -- every packet is acknowledged; lost ones are re-sent
- **Ordered** -- packets arrive in the right order (even if the network scrambles them)
- **Connection-based** -- you "dial" first (three-way handshake), then talk

SYN is short for "synchronise" and ACK for "acknowledge". Each side
says which number its packets will start counting from, and confirms
the other side's number.

```
Client                Server
  │── SYN ──────────────►│   "Can we talk?"
  │◄── SYN-ACK ──────────│   "Yes, ready!"
  │── ACK ──────────────►│   "Great, let's go!"
  │                       │
  │── Data ─────────────►│   "Here's my message"
  │◄── ACK ──────────────│   "Got it!"
```

## TCP in PyNet

```python
from pynet.tcp import TCPConnection, TCPState

conn = TCPConnection()
packets = conn.handshake()
# packets = (SYN, SYN-ACK, ACK)  -- a tuple of three TCPPackets
print(conn.state)  # ESTABLISHED
```

## What We Test

- A packet keeps its sequence number, ack number, flags and data, and can't be changed.
- The handshake sends exactly three packets: SYN, SYN-ACK, then ACK.
- The handshake packets carry the right sequence and ack numbers.
- After the handshake the connection is ESTABLISHED.
- Closing sends a FIN packet and the connection goes back to CLOSED.
- Shaking hands twice, or closing a connection that isn't open, raises an error.

## See It for Real

This page simulates TCP with plain objects: no real network is used. To open real, non-blocking
TCP connections on our own event loop, see [Streams](streams.md).

## What's Next

TCP is reliable, but all that checking takes extra time. What if speed
matters more?
Head to [UDP](udp.md).
