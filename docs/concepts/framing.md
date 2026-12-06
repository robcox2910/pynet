---
title: "Build your own message framing in Python: the page count on the envelope"
description: "How to cut a TCP byte stream into whole messages with a 4-byte length prefix, refuse oversized frames and survive timeouts, with runnable Python."
---

# Framing

## Envelopes with the Page Count on the Front

TCP delivers a river of bytes with no gaps. If you post two letters
back to back, they can arrive glued together, or one letter can arrive
in pieces. How does the reader know where one message ends?

Write the page count on the front of the envelope. Before every
message we write its length in 4 bytes. The reader reads those 4 bytes
first, then reads exactly that many more, and knows precisely where
the message stops. This is framing, and every message protocol in
PyNet is built on it.

## Words to Know

- A frame is one message with its length written in front.
- The payload is the message itself, without the length.
- A header is the small fixed part at the front that describes what
  follows. Here it is just the 4-byte length.
- A byte holds a number from 0 to 255. Four bytes together can hold a
  number up to just over 4 billion.
- Big-endian means the biggest part of the number comes first, the way
  we write 1,234 with the thousands first.
- Hex (hexadecimal) writes each byte as two characters from `0-9` and
  `a-f`, so `02` is 2 and `68` is 104 (the letter `h`).

## Try It

What a frame looks like, with no network at all:

```python
from pynet.framing import encode_frame

print(encode_frame(b"hi").hex(" "))
print(encode_frame(b"").hex(" "))
print(encode_frame(b"hello").hex(" "))
```

Output:

```
00 00 00 02 68 69
00 00 00 00
00 00 00 05 68 65 6c 6c 6f
```

And the real thing: a client sends a frame over a TCP connection and
the server reads it back whole.

```python
from pynet.framing import FramedConnection
from pynet.loop import Event, run
from pynet.streams import open_connection, start_server


async def main() -> None:
    done = Event()

    async def handler(reader, writer):
        conn = FramedConnection(reader, writer)
        print("got", await conn.recv_frame())
        conn.close()
        done.set()

    server = await start_server(handler, "127.0.0.1", 0)
    reader, writer = await open_connection("127.0.0.1", server.port)
    conn = FramedConnection(reader, writer)
    await conn.send_frame(b"hello")
    await done.wait()
    conn.close()
    await conn.wait_closed()
    server.close()
    await server.wait_closed()


run(main())
```

Output:

```
got b'hello'
```

`FramedConnection` wraps the reader and writer from
[Streams](streams.md). `send_frame` writes the length and the payload;
`recv_frame` reads the length with `read_exactly(4)`, then the payload
with `read_exactly(size)`.

## How It Works

```
 send_frame(b"hi")           send_frame(b"")

 +-------------+-------+     +-------------+
 | 00 00 00 02 | h  i  |     | 00 00 00 00 |
 +-------------+-------+     +-------------+
   4-byte size   payload       size 0, no payload
   (big-endian)

 On the wire, back to back:
 | 00 00 00 02 | h i | 00 00 00 00 | 00 00 00 03 | a b c |
 \_____ frame 1 _____/ \__ frame 2 _/ \_____ frame 3 _____/
```

In words: every frame starts with a 4-byte size, written big-endian, then that
many bytes of payload. `send_frame(b"hi")` sends `00 00 00 02` and then `h i`,
and `send_frame(b"")` sends just `00 00 00 00`. Frames go out back to back, so
the receiver reads a size, then exactly that many bytes, then the next size.

Many frames sent in one go still come out as separate frames, and a
frame that dribbles in a few bytes at a time is put back together.
Empty frames work too.

### The Rules

- Too big? A header claiming more than `max_frame_size` (16 MiB by
  default; a MiB is 1024 times 1024 bytes) is refused before the body
  is read. The connection is aborted, and `FrameTooLargeError` (with
  `.size` and `.limit`) is raised. Otherwise a liar could make us store
  gigabytes. Sending a payload over the limit is refused too.
- Goodbye or cut off? The other side closing between frames raises
  `ConnectionClosedError("peer closed")`. Closing halfway through a
  frame raises `ConnectionClosedError` mentioning `mid-frame`. Calling
  `recv_frame()` again keeps raising it.
- Safe to time out. `wait_for(conn.recv_frame(), 1.0)` may give up
  after the 4-byte size has arrived but before the body has. The
  connection keeps that size like a bookmark, so the next
  `recv_frame()` reads the rest of that frame. It never mistakes body
  bytes for a new size and falls out of step.

```
  [00 00 00 05] [h e] ... timeout!      bookmark: "5 bytes, body pending"
                [l l o] [00 00 00 03] [a b c]
  next recv_frame() -> b"hello"      then -> b"abc"
```

- One sender at a time. `send_frame` is not safe for several tasks at
  once, because their bytes could interleave. To share a connection,
  guard sends with a [`Lock`](sync-primitives.md).

## Why Does This Matter?

Any time you send separate messages over TCP, you need some way to
mark where each one ends. A chat app needs it, and so does RPC (a
remote procedure call, where one program asks another to run a
function), and so does the PyNet message protocol. A length prefix is the simplest and fastest, and lots of real
protocols use one. Text protocols that work line by line, like the ones
on the [SMTP](smtp.md) page, can use `read_until` instead.

## What We Test

- `encode_frame(b"hi")` is `00 00 00 02` then `hi`.
- Many frames in one write come out as separate frames.
- A frame dribbled across several writes is reassembled.
- Empty frames work.
- Oversize payloads are refused when encoding and sending.
- An oversize header closes the connection and never reads the body.
- Clean EOF and EOF in the middle of a frame (or of a header) are told
  apart.
- A `recv_frame()` that times out between the header and the body is
  finished by the next call, and the frame after it still reads
  correctly.

## What's Next

Frames are anonymous chunks of bytes. Give them names, call signs and
answers in [Messaging](messaging.md).
