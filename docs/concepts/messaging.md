---
title: "Build your own messaging protocol in Python: walkie-talkies with call signs"
description: "A small message protocol on top of framing: JSON envelopes with ids and methods, binary attachments, requests, replies and pushes over real sockets."
---

# Messaging

## Walkie-Talkies with Call Signs

On a walkie-talkie everyone shares one channel, so you say who you are
and what you want: "Base, this is Unit 42, requesting a weather report.
Over." Base answers "Unit 42, this is Base, sunny. Over." The call sign
lets you match each answer to the question that caused it, even when
several calls are in the air at once.

[Frames](framing.md) are just anonymous chunks of bytes. Messaging adds
the call signs: an envelope that says what kind of message this is,
which call it belongs to, and what is being asked.

## Words to Know

- A protocol is an agreed set of rules for a conversation, so both
  sides know what each message means.
- JSON is a way of writing data as text, such as
  `{"name": "x", "count": 2}`. Most programming languages can read it.
- An envelope is the JSON part of a message that says what the message
  is.
- A request is a question that expects an answer, called a response.
- A push is a one-way message: "for your information", with no answer
  expected.
- A method is the name of what is being asked for, such as `"echo"`.
- A handler is the function that runs when a message with a given
  method arrives.
- An attachment is a chunk of raw bytes sent along with a message, such
  as a picture.
- A codec (coder-decoder) turns messages into bytes and back again.
- A peer is one end of a conversation where both ends are equal: either
  side can ask, answer or push.

## Try It

Packing a message into frames and unpacking it again, with no network:

```python
from pynet.messaging import Message, MessageDecoder, MessageType, encode_message

message = Message(
    MessageType.PUSH, method="blob", body={"name": "x"}, attachments=(b"\x00\xff", b"hi")
)
frames = encode_message(message)
for frame in frames:
    print(frame)

decoder = MessageDecoder()
results = [decoder.feed(frame) for frame in frames]
print(results[:-1])
print(results[-1] == message)
```

Output:

```
b'J{"v":1,"type":"push","method":"blob","body":{"name":"x"},"attachments":2}'
b'B\x00\xff'
b'Bhi'
[None, None]
True
```

The decoder says `None` until the envelope and both attachments have
arrived, then hands back the finished `Message`.

And two peers talking over a real connection. `serve()` gives every new
connection its own `Peer` (your `setup` function registers its
handlers) and `connect()` dials out:

```python
from pynet.errors import RemoteError
from pynet.loop import Event, run, wait_for
from pynet.messaging import Message, Peer, Reply, connect, serve


async def main() -> None:
    news = Event()

    def setup_server(peer: Peer) -> None:
        async def echo(msg: Message) -> Reply:
            await peer.push("news", "someone called echo")
            return Reply(msg.body, msg.attachments)

        peer.on("echo", echo)

    def setup_client(peer: Peer) -> None:
        async def on_news(msg: Message) -> None:
            print("push:", msg.body)
            news.set()

        peer.on("news", on_news)
        peer.on_close(lambda cause: print("closed, cause:", cause))

    server = await serve("127.0.0.1", 0, setup_server, heartbeat_interval=None)
    client = await connect(
        "127.0.0.1", server.port, setup=setup_client, heartbeat_interval=None
    )
    reply = await client.request("echo", {"x": 1}, attachments=[b"\x00\xff"])
    print("reply:", reply.body, reply.attachments)
    await wait_for(news.wait(), 1.0)
    try:
        await client.request("nope")
    except RemoteError as error:
        print("error:", error.code)
    await client.close()
    server.close()
    await server.wait_closed()


run(main())
```

Output (the push was sent before the response, so it arrives first):

```
push: someone called echo
reply: {'x': 1} (b'\x00\xff',)
error: unknown_method
closed, cause: None
```

`heartbeat_interval=None` switches off the "are you still there?"
pings, which the [next page](heartbeats-and-reconnect.md) covers. For a
bigger example, `examples/chat_room.py` is a chat server that pushes
every line to every member: `uv run python examples/chat_room.py`.

## How It Works

### The Envelope

Every message starts with one JSON envelope:

```json
{"v":1,"type":"request","id":1,"method":"echo","body":{"x":1}}
```

| Key | Meaning |
|-----|---------|
| `v` | Protocol version (always written; must be `1`) |
| `type` | `request`, `response`, `error`, `push`, `ping` or `pong` |
| `id` | The call sign; required on request, response and error |
| `method` | What is asked for; required on request and push |
| `body` | Any JSON value (always written, may be `null`) |
| `attachments` | How many binary frames follow (written only when above 0) |

`id` and `method` are left out when they are `None`.

### Frame Layout

Each frame's payload starts with a one-byte kind: `J` for the JSON
envelope, `B` for raw attachment bytes.

```
frame 1: [J][{"v":1,"type":"push","method":"blob","body":null,"attachments":2}]
frame 2: [B][00 ff]
frame 3: [B][second attachment bytes]
```

Binary data is never turned into text, so there is no
[Base64](base64.md) bloat (Base64 makes data about a third bigger).

### Boxes Inside Boxes

A `body` can hold lists inside lists, like a box inside a box inside a
box. A sneaky sender could send a box nested 100,000 deep, hoping the
other end would get lost unpacking it and crash. So we set our own
rule: at most `MAX_NESTING` (100) levels. Anything deeper is refused
with a `ProtocolError`, both when sending and when receiving.

Why not just let Python complain? Because how deep Python can go is
different on different computers (a Mac and a Linux server disagree).
A rule we pick ourselves behaves the same everywhere.

### The `Peer`

The codec only packs and unpacks envelopes. A `Peer` is one
walkie-talkie: it owns a live connection, keeps track of its own call
signs, and does the talking and listening for you.

```
   client Peer                                    server Peer
   -----------                                    -----------
   request("echo", {"x":1})
     id 1 --->  {"type":"request","id":1,...}  --->  runs the "echo"
                                                     handler in its
   request("slow")                                   own task
     id 2 --->  {"type":"request","id":2,...}  --->  runs "slow" in
                                                     another task
     <---  {"type":"response","id":1,...}  <---  "echo" done first
   the id-1 caller wakes up
     <---  {"type":"response","id":2,...}  <---  "slow" done later
   the id-2 caller wakes up

     <---  {"type":"push","method":"news"}  <---  push(): no id,
   the "news" handler runs                        no answer expected
```

- Request and response. `await peer.request(method, body)` picks the
  next call sign (1, 2, 3, ...), sends the request, and waits for the
  answer with the same id. Every incoming request runs its handler in
  its own [task](tasks-and-await.md), so a slow call never holds up a
  fast one on the same connection. A handler returns a JSON value (the
  response body), or a `Reply(body, attachments)` when it wants to send
  bytes back too.
- Push. `await peer.push(method, body)` is "Unit 42, for your
  information, over": no call sign and no answer. Either side can push
  at any time. A push nobody registered a handler for is logged and
  dropped.
- Pushes on one connection are handled one at a time, in the order
  they arrived, like news read out from a single in-tray. The handler
  for the second push does not start until the first one has finished,
  even if the first one stops to `await sleep(...)`. So a push handler
  that waits a long time holds up the pushes behind it; hand slow work
  to `spawn(...)` if its order does not matter. (Requests are
  different: each gets its own task.)

```
  pushes in:  [news 1] [news 2] [news 3]
                 |
  push worker:  news 1 ......done -> news 2 ..done -> news 3 ..done
  requests:     each one in its own task, side by side
```

- Timeouts. `request(..., timeout=...)` (default 30 seconds) raises
  `TimeoutError` if no answer comes in time. If the answer turns up
  later, it is logged and ignored. The clock starts when you call
  `request`, and it covers sending the request too: if the other side
  has stopped reading, a big request could wait in the queue for ever,
  but the timeout still fires on time. (The message is never left
  half-sent: it goes out whole later, or not at all if the line
  closes.)
- One speaker at a time. Sends queue behind a
  [`Lock`](sync-primitives.md), so the attachment frames of one message
  never get mixed into another's. A message is always sent whole, even
  if the task that sent it is cancelled halfway through. A frame over
  the size limit raises `FrameTooLargeError` before anything is
  written, so nothing half-sent is left on the wire, and the next
  request works.

### When Things Go Wrong

Errors come back as an `error` message with body
`{"code": ..., "message": ...}`, and `request()` raises `RemoteError`
with `.code` and `.remote_message`:

| Code | When |
|------|------|
| `unknown_method` | No handler is registered for the method |
| `handler_error` | The handler raised (the exception is also reported to the loop) |
| `bad_message` | The request broke the protocol but had a usable `id` |
| `unsupported_version` | The request's `v` was not `1` |

A handler can also `raise RemoteError("not_found", "no such job")` on
purpose to send its own code. After any of these the connection keeps
working.

Other broken frames (with no usable `id`, or a type other than
`request`) are reported to the loop and skipped; a broken push, ping or
pong is never answered. Only framing errors (a cut-off or oversized
frame) end the connection. An incoming `ping` is answered with a `pong`
straight away.

### Hanging Up

`await peer.close()` hangs up (calling it twice is fine). When a
connection ends (we close, they close, or the cable is cut) the peer:

1. stops reading and cancels running handlers,
2. fails every waiting `request()` with `ConnectionClosedError` at
   once (without waiting for its timeout), even one that is still
   sending,
3. runs every `on_close(callback)` exactly once with the cause: `None`
   if we hung up, otherwise the error that ended the connection.

If the other side has stopped listening (its radio is on but nobody is
holding it), bytes we already queued could wait for ever. So hanging up
never waits for them: a message still being sent is cut off at once,
and anything else queued gets `CLOSE_GRACE` (1 second) before the line
is cut anyway.

## Why Does This Matter?

Any time two programs need to exchange named calls, answers and
notifications over one connection, they need something like this. A
job scheduler asking a remote machine to "start job 7", a game server
pushing "player joined", a chat room: all of them are requests and
pushes in envelopes. Real protocols use the same ideas: JSON-RPC,
which many code editors use to talk to language tools, sends JSON
messages with an `id` to match answers to questions, a `method` name
and the details of the call.

## What We Test

- The envelope for each message type has exactly the documented keys.
- Messages with attachments (including `b"\x00\xff"`) round-trip.
- The decoder waits until every attachment has arrived.
- Every protocol breach raises `ProtocolError`: unknown kind, orphan
  binary frame, bad UTF-8 or JSON, non-object JSON, wrong version
  (`unsupported_version`), unknown type, missing `id` or `method`, bad
  attachment count, NaN/Infinity, bodies nested deeper than
  `MAX_NESTING` (exactly `MAX_NESTING` still round-trips).
- The decoder is reusable after an error.
- Over real sockets: request/response, replies with attachments, pushes
  both ways, and a fast request overtaking a slow one on one
  connection.
- Two pushes back to back: the second push's handler starts only after
  the first (which sleeps) has finished.
- `unknown_method`, `handler_error` (and the connection still works
  afterwards), a handler's own `RemoteError`, `bad_message`,
  `unsupported_version`, junk frames, stray responses, ping/pong.
- A request timeout, with the late answer ignored; a huge request to a
  remote that never reads (no heartbeat) still times out on time.
- Big concurrent sends never interleave, and a cancelled sender never
  leaves half a message on the wire.
- An oversize attachment raises `FrameTooLargeError` with nothing sent,
  and the next request works.
- Closing while the remote has stopped reading returns promptly and
  fails the still-sending request with `ConnectionClosedError`.
- When the other side drops mid-request, the request fails with
  `ConnectionClosedError` well within a second; `on_close` runs once
  with the cause.

## What's Next

What if the other side goes silent without hanging up? Find out with
[Heartbeats](heartbeats-and-reconnect.md).
