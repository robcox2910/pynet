---
title: "Build your own heartbeats in Python: are you still there?"
description: "How a connection notices that the other side has silently died: pings on a timer, counting missed pongs and hanging up, with runnable Python."
---

# Heartbeats

## "Are You Still There?"

You are on the phone and the other end has gone quiet. Maybe they are
thinking. Maybe they walked off. Maybe the line died. You cannot tell
from silence alone, so you ask: "Hello? Are you still there?" If they
say "yes", fine. If you ask three times and hear nothing, you hang up
and assume the call is lost.

A TCP connection has the same problem. When the program at the other
end exits cleanly, we get a goodbye (end of file) straight away. But
when its computer freezes, loses power, or a cable is pulled somewhere
in between, nothing arrives at all: no goodbye, no error. The
connection looks open for ever. A heartbeat is the "are you still
there?": a tiny `ping` message sent on a timer, which the other side
answers with a `pong`.

## Words to Know

- A heartbeat is a small message sent regularly just to show you are
  alive, like a pulse.
- A ping is the "are you still there?" message, and a pong is the "yes,
  I'm here" answer.
- The interval is the time between one ping and the next.
- A missed pong is a ping that got no answer before the next ping was
  due.
- A peer is one end of a [messaging](messaging.md) connection.

## Try It

A hand-made server that reads everything and answers nothing, and a
client with a very fast heartbeat so the demo finishes quickly:

```python
from pynet.errors import ConnectionClosedError, HeartbeatTimeoutError
from pynet.framing import FramedConnection
from pynet.loop import get_running_loop, run, wait_for
from pynet.messaging import Peer, connect
from pynet.streams import StreamReader, StreamWriter, start_server


async def silent(reader: StreamReader, writer: StreamWriter) -> None:
    conn = FramedConnection(reader, writer)
    try:
        while True:
            await conn.recv_frame()  # read every ping, answer none
    except ConnectionClosedError:
        conn.abort()


async def main() -> None:
    server = await start_server(silent, "127.0.0.1", 0)
    began = get_running_loop().time()

    def setup(peer: Peer) -> None:
        def closed(cause: BaseException | None) -> None:
            elapsed = get_running_loop().time() - began
            dead = isinstance(cause, HeartbeatTimeoutError)
            print(f"closed after {elapsed:.1f}s, heartbeat death: {dead}")

        peer.on_close(closed)

    client = await connect(
        "127.0.0.1", server.port, setup=setup, heartbeat_interval=0.1, max_missed_pongs=2
    )
    await wait_for(client.wait_closed(), 5.0)
    server.close()
    await server.wait_closed()


run(main())
```

Output:

```
closed after 0.3s, heartbeat death: True
```

Three pings (at 0, 0.1 and 0.2 seconds) went unanswered. At 0.3
seconds that is more than `max_missed_pongs=2`, so the client hangs up.

For a demo that shows the pongs and then a server that freezes, run
`uv run python examples/heartbeat_demo.py`:

```
server: ping 1 -> pong
server: ping 2 -> pong
server: ping 3 -> pong
server: *freezes* (socket still open, nobody answering)
client: declared dead after 0.6s: HeartbeatTimeoutError
```

## How It Works

Every [`Peer`](messaging.md) has a heartbeat, on both ends, unless you
turn it off:

| Setting | Default | Meaning |
|---------|---------|---------|
| `heartbeat_interval` | `5.0` seconds | Time between pings (`None` turns sending off) |
| `max_missed_pongs` | `3` | Pings in a row that may go unanswered |

- Ping at once, then every interval. The first ping goes out when the
  peer starts, then one every `heartbeat_interval` seconds.
- Answer pings straight away. An incoming `ping` is answered with a
  `pong` by the reader itself (not by a handler task), copying its
  `body`. Even a peer with `heartbeat_interval=None` still answers.
- Count the silence. Each ping sent adds one to an "unanswered"
  counter. Anything that arrives from the other side resets it to zero:
  a `pong`, but also a request, a push, a response or their own `ping`.
  The rule is "have I heard a peep from them lately?" A pong is the
  usual peep, but any frame proves they are still there.
- Hang up. At ping time, if more than `max_missed_pongs` pings in a row
  are unanswered, the peer closes with `HeartbeatTimeoutError` (a kind
  of `ConnectionClosedError`). A silent remote is therefore declared
  dead `(max_missed_pongs + 1) * heartbeat_interval` seconds after the
  first ping: 20 seconds with the defaults.
- Pings are not calls. A ping carries no `id` (its `body` is just a
  counter: 1, 2, 3, ...), so a pong can never be mistaken for the
  answer to a `request`.

```
   client Peer                              silent server
   -----------                              -------------
   t=0   ping 1  ---------------------->    (frozen: reads, never answers)
         unanswered = 1
   t=5   ping 2  ---------------------->
         unanswered = 2
   t=10  ping 3  ---------------------->
         unanswered = 3
   t=15  ping 4  ---------------------->
         unanswered = 4
   t=20  4 > max_missed_pongs (3)
         close(HeartbeatTimeoutError)
           - every waiting request fails with ConnectionClosedError
           - on_close(cause) runs with the HeartbeatTimeoutError
           - the socket is cut at once (no waiting to flush)

   a healthy server answers each ping:
   t=0   ping 1  ---------------------->
         <----------------------  pong 1    unanswered = 0
```

Closing because the heartbeat stopped works exactly like any other
broken connection (see [Hanging Up](messaging.md#hanging-up)): waiting
requests fail at once, `on_close` callbacks run once with the cause,
and the socket is aborted instead of politely flushed, since nobody is
reading anyway. A send that is stuck because the remote stopped reading
does not stop the heartbeat either: each ping is sent from its own
task, so the clock keeps ticking.

### Why Any Frame Counts

Messages go out one at a time, so our ping waits in the queue behind
any big message already being sent. Picture a huge upload to a peer
that reads it slowly: our pings cannot get out, so no pongs come back,
yet the peer is perfectly healthy. If only pongs counted, we would hang
up on it. Because the other side heartbeats too (both ends do unless
you turn it off), its own pings keep arriving and keep our counter at
zero.

```
   us (sending a huge message)               slow reader
   t=0   [big message .......................>   reading slowly]
   t=1   ping 2 stuck in the queue             <-- their ping   unanswered = 0
   t=2   ping 3 stuck in the queue             <-- their ping   unanswered = 0
   ...   still alive: we keep hearing from them
```

A remote that has frozen completely sends nothing at all, so it is
still declared dead on time, even while our big send is stuck.

One caution remains. The slow reader's view of us also depends on
frames arriving whole. If a single frame takes longer than the death
time to arrive (a giant frame on a crawling link), the other side may
give up on us. For transfers like that, raise `heartbeat_interval` or
send the data in smaller pieces.

### Choosing Settings

- `heartbeat_interval=None` turns sending off. That suits short
  request-and-response conversations, or a partner on the same machine
  whose exit will show up as end of file anyway.
- A zero, NaN (not a number) or infinite interval is refused with
  `ValueError`, and so is a negative (or `True`/`False`)
  `max_missed_pongs`.
- Pick the interval as a trade: shorter notices a dead line sooner but
  sends more pings.

## Why Does This Matter?

A connection that is dead but looks alive is one of the nastiest bugs
in networking: requests wait for ever, and nobody knows anything is
wrong. Keep heartbeats on for any long-lived connection where you need
to know promptly that the other side is gone, such as a remote machine
that may lose power or a client on a flaky network. A job scheduler,
for example, can notice that one of its worker machines has vanished by
registering `on_close` and checking whether the cause is a
`HeartbeatTimeoutError`.

## What We Test

Time is driven by `FakeClock(autojump=True)` (see [Timers](timers.md)):
the sockets are real, but whenever the loop is idle the clock jumps
straight to the next timer, so many 5-second intervals pass in
milliseconds.

- Pings go out at once and then exactly every `heartbeat_interval`,
  with no `id` and a counting body; both `connect()` and `serve()`
  peers ping by default.
- `heartbeat_interval=None` sends no pings; a zero, NaN or infinite
  interval, or a negative (or `True`/`False`) `max_missed_pongs`, is
  refused with `ValueError`.
- A server that answers only every third ping keeps the connection
  alive well past the death time: each pong resets the count.
- A send that holds our pings up for ten intervals does not kill a
  healthy peer: the other side's own pings reset the count.
- A silent server is declared dead after exactly
  `(max_missed_pongs + 1) * heartbeat_interval`: `on_close` sees a
  `HeartbeatTimeoutError`, and a waiting request fails with
  `ConnectionClosedError` caused by it.
- A remote that stopped reading is declared dead even while a huge send
  is stuck behind back-pressure.
- A pong carrying a waiting request's id never settles that request,
  and a malformed `ping` or `push` with an id is reported, not answered
  with an `error`.

## What's Next

The heartbeat tells you the line is dead. What then? Ring back, politely:
[Reconnecting](reconnecting.md).
