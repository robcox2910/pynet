---
title: "Build your own WebSocket frames in Python: envelopes for words"
description: "Inside a real WebSocket frame: the header bits, payload lengths, masking with XOR, fragments, pings and the rules a reader checks, with runnable Python."
---

# WebSocket Frames

## Envelopes for Words

Once a [WebSocket](websocket-real.md) line is open, every message
travels in an envelope called a frame. The front of the envelope is a
tiny header that says what is inside, how long it is, and whether more
pieces of the same message are on their way. Then come the words
themselves.

A long letter can go in several envelopes, each marked "more to come",
with the last one marked "the end". And some envelopes are not letters
at all: they are quick "are you there?" and "yes, I'm here" notes, or
a "goodbye".

## Words to Know

- A frame is one envelope: a header followed by a payload (the words).
- A bit is the smallest piece of data: a 0 or a 1. A byte is 8 bits.
- A flag is a single bit used as a yes/no switch.
- An opcode (operation code) is a small number that says what kind of
  frame this is: text, binary, a continuation of an earlier piece, or a
  control frame.
- A control frame is a short housekeeping frame: `CLOSE`, `PING` or
  `PONG`.
- A fragment is one piece of a message that was split across several
  frames.
- XOR ("exclusive or") compares two bits and gives 1 when they differ
  and 0 when they match. Doing it twice with the same key gives back
  what you started with.
- Masking is scrambling the payload with XOR and a 4-byte key.

## Try It

Build a masked text frame for `"Hello"`, then read it back through a
pipe (see [Streams](streams.md)):

```python
import os

from pynet.loop import run
from pynet.streams import pipe_reader
from pynet.ws import Frame, Opcode, encode_ws_frame, read_ws_frame

MASK = bytes([0x37, 0xFA, 0x21, 0x3D])
wire = encode_ws_frame(Frame(True, Opcode.TEXT, b"Hello"), mask_key=MASK)
print(wire.hex())


async def main():
    read_fd, write_fd = os.pipe()
    os.write(write_fd, wire)
    os.close(write_fd)
    return await read_ws_frame(pipe_reader(read_fd), max_payload=1024, expect_masked=True)


print(run(main()))
```

Output:

```
818537fa213d7f9f4d5158
Frame(fin=True, opcode=<Opcode.TEXT: 1>, payload=b'Hello')
```

Reading the bytes in pairs: `81` is FIN plus the `TEXT` opcode, `85`
is the mask flag plus a length of 5, `37fa213d` is the mask key, and
`7f9f4d5158` is "Hello" scrambled. This is the masked example from
section 5.7 of RFC 6455, the WebSocket rule book.

## How It Works

### The Header

```
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-------+-+-------------+-------------------------------+
|F|R|R|R| opcode|M| payload len |   extended payload length     |
|I|S|S|S|  (4)  |A|    (7)      |   (16 or 64 bits, if needed)  |
|N|V|V|V|       |S|             |                               |
| |1|2|3|       |K|             |                               |
+-+-+-+-+-------+-+-------------+-------------------------------+
| masking key (4 bytes, only if MASK = 1) | payload ...         |
+-----------------------------------------+---------------------+
```

In words: read the header left to right, one bit at a time: FIN (1 bit), RSV1,
RSV2 and RSV3 (1 bit each), the opcode (4 bits), MASK (1 bit) and the payload
length (7 bits). If needed, an extended payload length of 16 or 64 bits comes
next, then the 4-byte masking key if MASK is 1, and then the payload.

- FIN: 1 means "this is the last piece of the message".
- RSV1-3: reserved for future use; they must be 0, and we reject
  anything else.
- opcode: `TEXT`, `BINARY`, `CONTINUATION`, or the control frames
  `CLOSE`, `PING` and `PONG`. Control frames must be whole (FIN set) and
  at most 125 bytes. An unknown opcode is rejected.
- MASK: 1 when a 4-byte key follows. Clients must mask; servers must
  not. A frame that breaks this is rejected.
- payload len: 0 to 125 is the length itself. 126 means "the real
  length is in the next 2 bytes"; 127 means "the next 8 bytes". The
  shortest form must be used, and a sender that wastes bytes is
  rejected.

### Masking: Scrambling with a Stencil

The client picks a random 4-byte key and XORs byte `i` of the payload
with `key[i % 4]`. XOR undoes itself, so the server applies the same
stencil to read the words. It is not encryption (the key is right
there in the frame). It only stops a client's bytes from looking like
HTTP to a confused proxy (a computer in the middle that passes web
traffic along). `apply_mask` repeats the key to the payload's length
and XORs it all at once as one big whole number, which keeps even 1 MiB
quick.

### Reading Safely

- `read_ws_frame` checks the announced length against `max_payload`
  before reading a single payload byte (`FrameTooLargeError`), so a
  liar cannot make us store gigabytes. A stream that ends in the middle
  of a frame raises `ConnectionClosedError`.
- `read_ws_frame` is a one-off read. A frame arrives in steps (header,
  length, mask key, payload), and if a timeout cancels the read
  halfway, the steps already done are lost. For reading frame after
  frame, keep a `FrameReader(reader, expect_masked=...)`: each
  `await frames.read(max_payload)` writes down every finished step, so
  a read cut off by a timeout is picked up by the next one.

### Pieces and Pings Inside a Conversation

A [`WebSocket`](websocket-real.md) reads frames for you and:

- Glues fragments together. A long message may arrive as `TEXT` with
  FIN=0, then `CONTINUATION` frames until one with FIN=1. You only ever
  see the finished message. The pieces collected so far live on the
  `WebSocket` itself, so `wait_for(ws.recv(), 1.0)` can time out in the
  middle of a message and the next `recv()` still gets all of it.
- Answers `PING` with a `PONG` carrying the same bytes, even between
  fragments. Pongs it receives are skipped.
- Hangs up on broken rules with the matching close code: bad UTF-8 is
  1007, a message bigger than `max_message_size` is 1009, an unmasked
  client frame or a stray or overlapping fragment is 1002.

## Why Does This Matter?

Every message between a browser and a WebSocket server, in every
chat app and online game that uses WebSockets, is wrapped exactly like
this. Reading the bytes by hand shows there is nothing mysterious about
them: a couple of header bytes, maybe a length and a key, then the
words. It also shows why a careful reader checks every field: the other
side could be buggy, or trying to trick it.

## What We Test

- The RFC 6455 section 5.7 examples, masked and unmasked.
- 16-bit and 64-bit length forms round-trip; non-minimal forms are
  rejected.
- Reserved bits, unknown opcodes, bad control frames and mask
  mismatches.
- Oversize frames fail before the payload is read; a cut-off stream is
  a closed connection.
- `apply_mask` equals the byte-by-byte definition on 1 MiB.
- A `TEXT` fin=0 + `CONTINUATION` fin=1 pair is reassembled, even with
  a ping between.
- A `recv()` that times out after one fragment and half of the next
  frame is finished by the next `recv()`, which returns the whole
  message.
- Pings are answered with matching pongs; pongs are skipped.
- An empty CLOSE is 1005; a 1-byte CLOSE or reserved code is 1002.
- Bad UTF-8 is 1007, oversize messages (one frame or several) are
  1009, unmasked client frames and stray or overlapping fragments are
  1002.

## What's Next

The phone line is real. Last stop: how does our home-made loop compare
with the one in Python's standard library? See
[Our Loop vs asyncio](our-loop-vs-asyncio.md).
