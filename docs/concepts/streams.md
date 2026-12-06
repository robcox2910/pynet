---
title: "Build your own streams in Python: water pipes with a tap"
description: "Non-blocking readers and writers over TCP sockets and pipes, built on a hand-made event loop: buffers, back-pressure, EOF, servers and clients."
---

# Streams

## Water Pipes with a Tap

A network connection is like a water pipe between two programs.

- At your end there is a tap (the `StreamReader`). You turn it on
  (`await reader.read()`) when you want water. While the tap is off,
  nobody needs to watch the pipe.
- To send water the other way you pour into a bucket (the
  `StreamWriter`). The pipe takes what it can straight away; whatever
  does not fit waits in the bucket.
- If the far end is slow to drink, the bucket fills up. The rule is
  "don't overfill the bucket": `await writer.drain()` makes you wait
  while the bucket is above the high-water line, until it has emptied
  down to the low-water line.

## Words to Know

- A stream is a flow of bytes with no gaps or edges, like water in a
  pipe. You can read as many or as few bytes as you like at a time.
- A socket is one end of a network connection. TCP (see the
  [TCP](tcp.md) page) is the kind of connection that delivers every
  byte, in order, or tells you it could not.
- A file descriptor (fd) is the small number the operating system uses
  to name an open file, pipe or connection.
- Blocking means "stop the whole thread until this is done".
  Non-blocking means "do what you can right now and tell me if you had
  to stop". Every call on this page is non-blocking, so the
  [event loop](event-loop.md) keeps serving everyone else.
- A buffer is a holding area for bytes: the reader's buffer holds bytes
  that have arrived but you have not asked for yet, and the writer's
  bucket holds bytes that have not gone out yet.
- Back-pressure is the slow reader pushing back on the fast writer:
  when the bucket is full, the writer has to wait.
- EOF (end of file) means the other side has finished sending. Reading
  at EOF gives `b""`.
- A server waits for connections on a port (a numbered door on a
  computer). A client dials a server's address and port.
- An interface is one of the computer's network connections, such as
  Wi-Fi or `localhost` (the computer talking to itself, at
  `127.0.0.1`). IPv4 addresses look like `127.0.0.1`; the newer IPv6
  ones look like `::1`.

## Try It

A pipe inside one program, written and then read:

```python
import os

from pynet.loop import run
from pynet.streams import pipe_reader, pipe_writer


async def main() -> None:
    read_fd, write_fd = os.pipe()  # a pipe: two file descriptors, one each end
    reader = pipe_reader(read_fd)
    writer = pipe_writer(write_fd)

    writer.write(b"one\ntwo\n")
    await writer.drain()
    writer.close()  # closing our end means "no more water"
    await writer.wait_closed()

    print(await reader.read_until())  # up to and including b"\n"
    print(await reader.read_until())
    print(await reader.read())  # b"" means EOF: the other end has finished


run(main())
```

Output:

```
b'one\n'
b'two\n'
b''
```

A real TCP echo server and a client that talks to it, both in one
program:

```python
from pynet.loop import run
from pynet.streams import open_connection, start_server


async def echo(reader, writer):
    line = await reader.read_until()
    writer.write(line)
    await writer.drain()


async def main():
    async with await start_server(echo, "127.0.0.1", 0) as server:
        reader, writer = await open_connection("127.0.0.1", server.port)
        writer.write(b"hello\n")
        await writer.drain()
        print(await reader.read_until())
        writer.close()
        await writer.wait_closed()


run(main())
```

Output:

```
b'hello\n'
```

Port `0` asks the operating system for any free port, and
`server.port` tells us which one it picked. There is a complete echo
server in `examples/echo_server.py`: run
`uv run python examples/echo_server.py`, then type into
`nc 127.0.0.1 8888` in another terminal (`nc`, or netcat, is a small
tool for talking to a port by hand).

## How It Works

### Reading and Writing

The loop only watches a file descriptor while somebody actually needs
it:

- Reading. `read`, `read_exactly` and `read_until` look in the
  reader's buffer (a `bytearray`) first. If there is not enough, the
  reader asks the loop to watch the fd (`add_reader`), sleeps on a
  [future](tasks-and-await.md), and removes the watch again when the
  data arrives, or when the read is cancelled (for example by a
  timeout). So a timed-out read never leaves a stale watch behind, and
  the next read works.
- Writing. `write` tries to `send` at once. Whatever the kernel (the
  core of the operating system) would not take goes into the bucket,
  and the loop is asked to say when the fd is writable (`add_writer`)
  until the bucket is empty.

```
 writer.write(data)                         peer's tap
      |                                          ^
      v                                          |
 +-----------+   send() what fits   +--------------------+
 |  bucket   | -------------------> | kernel buffers ... |
 | (buffer)  |                      +--------------------+
 +-----------+
 |~~~~~~~~~~~| <- high water (64 KiB): drain() starts waiting here
 |           |
 |~~~~~~~~~~~| <- low water (16 KiB): ...and wakes up here
 +-----------+
```

In words: `writer.write(data)` puts data in the bucket, and the writer `send()`s
as much as fits into the kernel's buffers, which empty towards the other side.
When the bucket holds 64 KiB (the high water mark), `drain()` starts waiting,
and it wakes up again once the bucket is down to 16 KiB (the low water mark).

(A KiB, or kibibyte, is 1024 bytes.)

### The Three Ways to Read

- `read()` waits for EOF and gives everything that arrived.
  `read(n)` gives up to `n` bytes as soon as there are any. Both give
  `b""` at EOF.
- `read_exactly(n)` waits for exactly `n` bytes.
- `read_until(sep)` waits until it sees `sep` (a newline, `b"\n"`, by
  default) and gives everything up to and including it.
- If EOF comes first, `read_exactly` and `read_until` raise
  `IncompleteReadError`, whose `.partial` holds the bytes that did
  arrive.
- `read_until` raises `LimitOverrunError` if the answer would be longer
  than `limit` (64 KiB by default), leaving the buffer untouched.

### House Rules

- One fd, one transport. A TCP socket's reader and writer share one
  registration with the loop. `writer.close()` closes the whole socket
  (we do not support closing just the sending half, which some
  libraries call `write_eof`); the reader then sees EOF.
- Closing flushes first. `close()` waits for the bucket to empty, then
  closes. `abort()` throws the bucket away and closes now.
- Writing after `close()` raises `ConnectionClosedError`.
- Peer reset. Sometimes the other side resets the connection (hangs up
  abruptly, without a proper goodbye). The writer records it. The
  `write` that finds out returns quietly; the next `drain()` or
  `write()` raises `ConnectionClosedError`, and so does a `drain()`
  that was already waiting, whoever found the reset. The reader sees a
  reset as plain EOF (bytes already in its buffer are still handed
  over).

### Servers

- `start_server(handler, host, port)` turns on `SO_REUSEADDR` (so a
  restarted server can use its port again straight away) and runs each
  connection's `handler(reader, writer)` in its own task.
- A building can have more than one front door. `host=""` (or `None`)
  means "every interface", so the server listens on IPv4 `0.0.0.0` and,
  if the machine has IPv6, on `::`: one socket each, all on the same
  port. A name such as `"localhost"` gets a socket for every address it
  stands for (`127.0.0.1` and `::1`). `Server.port` is the one shared
  port and `Server.sockets` lists the listening sockets.
- If a handler raises, the error goes to the loop's error reporter,
  that connection is closed, and the server keeps accepting.
- `Server.close()` stops accepting. `wait_closed()` waits for the
  listening sockets to close (not for running handlers to finish).
  Using the server in `async with` does both for you.
- Out of file descriptors. Every connection costs a file descriptor,
  and a program only gets so many. When `accept` fails (say with
  `EMFILE`, "too many open files"), the caller is still waiting at the
  door, so the loop would hear the doorbell again on every turn and
  spin. Instead the server stops listening for a short pause
  (`ACCEPT_PAUSE`, 0.1 s, doubling each time it fails again up to
  `ACCEPT_PAUSE_MAX`, 1 s), reports the error once per pause, then
  opens the door again. If setting up an accepted connection fails,
  that one socket is closed and reported, and the server carries on
  with the next caller.

### Clients

- `open_connection(host, port)` uses IP addresses as they are, and
  looks names up with `getaddrinfo` on a
  [helper thread](threads.md) (`run_in_thread`), so the loop never
  blocks.
- The connect itself is non-blocking. A refused connection (nobody
  listening on that port) raises `NetConnectionError`.

### Pipes

- `pipe_reader(fd)` and `pipe_writer(fd)` give the same reader and
  writer over a pipe (using `os.read` and `os.write`).
- The pipe reader closes its fd at EOF, or when you call
  `reader.close()` for a pipe you will not read to the end. The pipe
  writer closes its fd on `close()`.
- [Subprocesses](subprocesses.md) use these for a child's `stdin`,
  `stdout` and `stderr`.

## Why Does This Matter?

Streams are how the rest of PyNet talks: messages, heartbeats and
WebSockets all sit on top of them. Use `start_server` for a server and
`open_connection` for a client. Whenever you write a lot, call
`await writer.drain()` after `write`, so a slow reader cannot make your
bucket grow for ever and eat all the computer's memory. Python's
`asyncio` streams work the same way, with almost the same names.

## What We Test

- An echo server round-trips a line; port 0 reports the real port.
- A server on `""` accepts a connection to `127.0.0.1` (and `::1` where
  IPv6 exists), with every listening socket on the same port.
- `read`, `read_exactly` and `read_until` (with a custom separator and
  a `limit`), including EOF behaviour and `IncompleteReadError.partial`.
- A peer that never reads makes `drain()` wait (it times out), and a
  peer that does read lets it finish.
- Writing after `close()`, and draining after a peer reset, raise
  `ConnectionClosedError`, even when the reader is the one that finds
  the reset, or `abort()` throws the bucket away during a `drain()`.
- A handler that raises is reported, its connection is closed, and the
  server accepts the next connection.
- An `accept` that keeps failing with `EMFILE` pauses the listener (a
  handful of tries in 0.2 s, not thousands), reports once per pause,
  and the server accepts again once file descriptors are free; a
  connection whose setup fails is closed, not leaked.
- A read cancelled by a timeout removes its fd from the selector, and
  the next read on the same stream works.
- Refused connections, a port already in use, a closed server,
  host-name lookup, and pipes in both directions.

## What's Next

A stream is a river of bytes with no edges. Head to
[Framing](framing.md) to learn how to cut it into whole messages.
