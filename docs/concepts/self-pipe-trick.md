---
title: "Build your own self-pipe trick in Python: a doorbell for the event loop"
description: "How another thread wakes a sleeping event loop with a socketpair doorbell, and how the loop watches sockets and pipes with add_reader and add_writer."
---

# The Self-Pipe Trick

## A Doorbell the Waiter Can Hear

The waiter (our [event loop](event-loop.md)) naps in the kitchen until
a timer rings or a customer waves. But what if someone in another room
(another thread) has a new order? The waiter is asleep and cannot see
them.

The fix: install a doorbell. The waiter always listens for it, even
while napping. Anyone can press it to say "wake up, there is work!"

## Words to Know

- A file descriptor (fd for short) is the small whole number the
  operating system uses to name something your program has open: a
  file, a pipe or a network connection. Think of it as a door number.
  Python gives you one with `.fileno()`.
- A socket is one end of a connection that programs use to send bytes
  to each other, usually across a network.
- A pipe is a one-way tube for bytes between two ends inside one
  computer: whatever goes in one end comes out of the other.
- `socket.socketpair()` makes two sockets that are already connected to
  each other, like a pipe that works in both directions.
- Readable means "there are bytes waiting for you, so reading will not
  have to wait". Writable means "there is room, so writing will not have
  to wait".
- The selector is the part of the loop that waits on `select` (see
  [The Event Loop](event-loop.md)). You register a file descriptor with
  it, and it tells you when that one becomes readable or writable.

## Try It

A helper thread wakes a loop that has nothing else to do:

```python
import threading
import time

from pynet.loop import EventLoop

loop = EventLoop()


def helper() -> None:
    time.sleep(0.1)  # the helper does some work in its own thread
    loop.call_soon_threadsafe(lambda: print("the helper rang the doorbell"))
    loop.call_soon_threadsafe(loop.stop)


threading.Thread(target=helper).start()
loop.run_forever()  # nothing to do yet, so the loop sleeps until the bell
loop.close()
```

Output:

```
the helper rang the doorbell
```

With no jobs and no timers, `run_forever` sleeps in `select` with no
time limit. Without the doorbell, it would never wake up.

The same door-watching works for any file descriptor. Here the loop
calls us back when bytes arrive on a socket:

```python
import socket

from pynet.loop import EventLoop

loop = EventLoop()
a, b = socket.socketpair()
loop.add_reader(a.fileno(), lambda: print("got", a.recv(10)))
b.send(b"hi")
loop.run_once()
loop.remove_reader(a.fileno())
loop.close()
```

Output:

```
got b'hi'
```

## How It Works

```
 other thread                       loop thread
 ------------                       -----------
 call_soon_threadsafe(cb)
   1. lock, add cb to ready queue
   2. write 1 byte  ------>  [socketpair]  ------>  select() wakes up
                                                     drain the bytes
                                                     run cb
```

- The doorbell is a `socket.socketpair()`. The loop registers one end
  with its selector, so `select` always listens to it. Writing one byte
  to the other end makes the first end readable, so `select` returns.
- `call_soon_threadsafe` first adds the callback to the ready line
  while holding a lock (so two threads cannot add at the same moment
  and spoil the line), then writes the byte.
- On its next turn the loop reads the waiting bytes out of the bell (it
  drains them) and runs the new jobs.
- If the bell is already full of unread bytes, a ring is already
  waiting, so the extra byte is simply skipped (the `BlockingIOError`
  that says "full" is ignored).
- The loop's own doorbell never counts as work, so an idle loop sleeps
  in `select` instead of spinning.

The name comes from Unix, where people first did this with a pipe from
a program to itself: a "self-pipe". We use a socketpair, which does the
same job.

### Watching Doors

- `add_reader(fd, cb)` calls `cb` whenever `fd` is readable.
  `add_writer(fd, cb)` calls `cb` whenever it is writable.
- `remove_reader(fd)` and `remove_writer(fd)` stop watching.
- One fd may have a reader and a writer at once. Adding a second reader
  replaces the first.
- A callback that keeps scheduling itself with `call_soon` cannot
  starve sockets or timers, because the loop always checks `select`
  each turn (with no wait if jobs are ready).

## Why Does This Matter?

This is the moment the loop starts hearing the outside world. Every
real connection in the rest of the path (sockets, pipes to child
programs, WebSockets) is watched with `add_reader` and `add_writer`.
And whenever another thread has news for the loop, such as a
[worker thread](threads.md) with a result, it rings the doorbell with
`call_soon_threadsafe`. Plain `call_soon` is only for code already
running on the loop's own thread, because it does not take the lock or
ring the bell.

## What We Test

- Readers and writers fire, can be removed, and can share one fd.
- A sleeping loop wakes when another thread calls
  `call_soon_threadsafe`.
- An idle loop makes only a few `select` calls (no spinning).
- A callback that reschedules itself cannot starve sockets or timers.

## What's Next

The loop can now hear the outside world, including when a child program
finishes. Head to [Subprocesses](subprocesses.md) to run other programs
from your own.
