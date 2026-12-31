---
title: "Build your own reconnecting client in Python: calling back politely"
description: "How a client redials a lost server with exponential backoff and jitter, reports connection events and refuses to send while the line is down."
---

# Reconnecting

## Calling Back Politely

The line has gone dead. If you were on the phone, you would ring back,
but not a hundred times a second. You would try again in a moment, then
wait a bit longer, then longer still. And if the whole office was cut
off at once, you would not all ring at exactly the same second.

A `ReconnectingClient` does exactly that. It keeps one
[`Peer`](messaging.md) connected to a server, and whenever the
connection is lost (the server restarts, the network blips, the
[heartbeat](heartbeats-and-reconnect.md) gives up) it redials.

## Words to Know

- To redial is to try to connect again.
- Backoff is waiting before trying again. Exponential backoff doubles
  the wait after each failure: 0.5 seconds, then 1, then 2, then 4.
- A cap is the most it is ever allowed to wait.
- Jitter is a small random nudge added to each wait, so that many
  clients do not all try at the same moment.
- A thundering herd is what happens without jitter: lots of clients
  that lost the same server all knock at once, and knock it over again.

## Try It

The waits, worked out by `backoff_delay`, with no jitter and with 10%
jitter. The random numbers come from a seeded generator, so you get the
same ones every time:

```python
import random

from pynet.messaging import backoff_delay

rng = random.Random(1)
for attempt in range(8):
    plain = backoff_delay(attempt, initial=0.5, maximum=30, jitter=0, rng=rng)
    nudged = backoff_delay(attempt, initial=0.5, maximum=30, jitter=0.1, rng=rng)
    print(f"attempt {attempt}: wait {plain:5.1f} s, with jitter {nudged:5.2f} s")
```

Output:

```
attempt 0: wait   0.5 s, with jitter  0.53 s
attempt 1: wait   1.0 s, with jitter  0.95 s
attempt 2: wait   2.0 s, with jitter  1.98 s
attempt 3: wait   4.0 s, with jitter  4.23 s
attempt 4: wait   8.0 s, with jitter  7.25 s
attempt 5: wait  16.0 s, with jitter 15.78 s
attempt 6: wait  30.0 s, with jitter 27.01 s
attempt 7: wait  30.0 s, with jitter 31.33 s
```

And the client for real. The server turns up late, then restarts on the
same port. Short backoffs keep the demo quick:

```python
from pynet.errors import NotConnectedError
from pynet.loop import Event, run, sleep
from pynet.messaging import ConnectionEvent, JsonValue, Message, Peer, ReconnectingClient, serve

HOST = "127.0.0.1"
server_peers: list[Peer] = []


async def echo(msg: Message) -> JsonValue:
    return msg.body


def server_setup(peer: Peer) -> None:
    peer.on("echo", echo)
    server_peers.append(peer)


async def main() -> None:
    # Find a free port and let it go: the server will turn up there later.
    probe = await serve(HOST, 0, server_setup)
    port = probe.port
    probe.close()
    await probe.wait_closed()

    reconnected = Event()

    def on_event(event: ConnectionEvent) -> None:
        print("client:", event)
        if event is ConnectionEvent.RECONNECTED:
            reconnected.set()

    client = ReconnectingClient(HOST, port, initial_backoff=0.05, max_backoff=0.4)
    client.on_event(on_event)
    client.start()

    try:
        await client.request("echo", "too early")
    except NotConnectedError:
        print("request while down: NotConnectedError")

    await sleep(0.2)  # the client redials meanwhile and is refused
    server = await serve(HOST, port, server_setup)
    await client.wait_connected(timeout=5.0)
    print("echo:", (await client.request("echo", "hello")).body)

    print("server: restarting")
    server.close()
    await server.wait_closed()
    for peer in server_peers:
        await peer.close()
    await sleep(0.2)
    server = await serve(HOST, port, server_setup)
    await reconnected.wait()
    print("echo:", (await client.request("echo", "hello again")).body)

    await client.stop()
    server.close()
    await server.wait_closed()


run(main())
```

Output:

```
request while down: NotConnectedError
client: connected
echo: hello
server: restarting
client: disconnected
client: reconnected
echo: hello again
client: disconnected
```

The last `disconnected` comes from `stop()` closing the connection.

## How It Works

### Backoff and Jitter

- Exponential backoff. Wait `initial_backoff` (0.5 s) after the first
  failure, then double it each time (1 s, 2 s, 4 s ...), but never more
  than `max_backoff` (30 s). A server that is down for an hour gets one
  knock every 30 seconds, instead of a flood.
- Jitter. Each wait is nudged by a random amount, up to `jitter` (0.1
  means up to 10% either way). If a hundred clients lost the same
  server at the same moment, jitter spreads their redials out.
- Start over after success. Once a call gets through, the next drop
  starts again from 0.5 s.
- The wait never overflows, even after thousands of failed attempts:
  once doubling would make a number too big for Python's floats, the
  wait is simply the cap.

```
   delay = min(max_backoff, initial_backoff * 2**attempt) * (1 + random(-jitter, +jitter))

   time --->
   dial  x . x . . x . . . . x . . . . . . . . x . . . . . . . . . . . . . . . . . o
         0  0.5   1.5       3.5               7.5                               15.5
         x = refused     o = connected          (no jitter shown)

   three clients losing the same server, with jitter:
   client A   x . . x . . . . . x
   client B   x . . . x . . . . . . x          <- spread out, not all at once
   client C   x . . x . . . . . . x
```

### Events

`on_event(cb)` tells you what is happening, with a `ConnectionEvent`:

| Event | When |
|-------|------|
| `CONNECTED` | The first successful connection |
| `DISCONNECTED` | A connection that was up has gone |
| `RECONNECTED` | Any later successful connection |

A dial that is refused fires nothing, since there was no connection to
lose. Callbacks run straight away (not in a task); one that raises is
reported to the loop and the others still run.

### While the Line Is Down

- `request` and `push` work just like a `Peer`'s, but while there is no
  connection they raise `NotConnectedError` at once.
- Nothing is queued up to be sent later, and nothing is replayed after
  reconnecting. Only the caller knows whether "start job 7" is safe to
  send twice.
- To wait for the line, call `await client.wait_connected(timeout)`.
  It raises `TimeoutError` if the time runs out.
- `setup` runs on every new `Peer`, so the handlers it registers are
  there again after each reconnect, and the server can call the
  client's methods on the new connection just as before.

### Stopping

`stop()` cancels the redial loop (even in the middle of a backoff) and
closes the connection. If one was up, that sends one last
`DISCONNECTED`; after that the client is silent for good (it cannot be
started again), and anyone in `wait_connected` gets
`NotConnectedError`. Calling `stop()` twice is safe.

## Why Does This Matter?

Servers restart, Wi-Fi drops, cables get knocked out. A program that
should stay connected on its own, like a worker machine that must find
its job scheduler again after the scheduler restarts, needs to redial
by itself, without hammering the server while it is trying to come
back. Exponential backoff with jitter is how real systems do it; the
same pattern is widely used for retrying web requests.

Use plain `connect` for one-off conversations, where giving up and
reporting the error is the right answer.

## What We Test

- `backoff_delay` doubles from 0.5 s and caps at 30 s (no jitter),
  stays within `jitter` either way of that (and really varies), and
  does not overflow after thousands of attempts.
- With `connect` swapped for a script (so only timers move the clock),
  dials happen at exactly 0, 0.5, 1.5 and 3.5 s, and after a good
  connection drops the waits start again from 0.5 s.
- A client started before its server connects once the server appears;
  a server restarted on the same port is redialled, giving events
  `CONNECTED, DISCONNECTED, RECONNECTED`, and `setup`'s handlers work
  on the new connection.
- `request` and `push` raise `NotConnectedError` while down;
  `wait_connected` times out with `TimeoutError`.
- `stop()` cancels the redial loop (a server that appears afterwards is
  never dialled), closes a live connection with one `DISCONNECTED`, is
  safe to call twice, and wakes `wait_connected` waiters.
- A `setup` or event callback that raises is reported to the loop, and
  the client carries on.

## What's Next

Our messages so far travel between two Python programs. To talk to a
web browser we need its language, HTTP, read and written strictly:
[HTTP Messages](http-messages.md).
