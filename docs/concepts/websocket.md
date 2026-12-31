---
title: "Build your own WebSocket simulation in Python: a phone call, not letters"
description: "How a WebSocket upgrades an HTTP request into a two-way connection, and what frames and opcodes are, simulated in Python."
---

# WebSocket

## A Phone Call (Not Letters)

HTTP is like sending letters -- you write one, mail it, wait for a
reply, then write another. Each letter is independent.

A **WebSocket** is like a phone call -- you dial once, and then both
sides can talk whenever they want, as many times as they want, until
someone hangs up.

## When to Use WebSocket

- **Chat apps** -- new messages appear instantly
- **Live sports scores** -- updates push to you automatically
- **Multiplayer games** -- constant back-and-forth
- **Stock tickers** -- prices update in real time

## The Upgrade

WebSocket starts as an HTTP request, then "upgrades" to a persistent
connection:

```
Client: "Hey, can we switch to WebSocket?"
  (HTTP GET with Upgrade: websocket header)

Server: "Sure, switching now."
  (HTTP 101 Switching Protocols)

Now both sides can send messages anytime.
```

## WebSocket Frames in PyNet

```python
from pynet.websocket import WebSocketFrame, make_handshake

# The upgrade request: plain HTTP text asking to switch.
handshake = make_handshake("example.com", "/chat")
print(handshake)
# GET /chat HTTP/1.1
# Host: example.com
# Upgrade: websocket
# Connection: Upgrade
# Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
# Sec-WebSocket-Version: 13

# A text message frame
frame = WebSocketFrame.text("Hello!")
print(frame.opcode)   # 1 (text)
print(frame.payload)  # Hello!
```

A **frame** is one message on a WebSocket. Its **opcode** is a small
number that says what kind of frame it is: 1 for text, 2 for binary
data, 8 for "goodbye", and 9 and 10 for ping and pong. The key here is
the example key from the WebSocket standard (RFC 6455); a real client
picks a random one each time.

## What We Test

- Handshake request is valid HTTP with upgrade headers.
- Text frames carry the right opcode and payload, and close, binary,
  ping and pong frames use their own opcodes.
- A frame can't be changed after it's made.

In PyNet a `WebSocketFrame` is a simple data holder (opcode + payload);
it does not serialise itself to the real over-the-wire binary format.
Encoding a frame into actual bytes is a great exercise to try yourself.

## See It for Real

This page is a simulation. To see the real opening handshake, read
[WebSocket, For Real](websocket-real.md).

## What's Next

We've covered real-time connections. What about email?
Head to [SMTP](smtp.md).
