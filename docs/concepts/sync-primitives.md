---
title: "Build your own Event, Queue, Lock and Semaphore in Python"
description: "How tasks on one event loop coordinate: a starting pistol, a conveyor belt, a bathroom key and a car park, built from scratch with runnable Python."
---

# Sync Primitives

## Pistol, Conveyor Belt, Key and Car Park

[Tasks](tasks-and-await.md) share one kitchen, so they need house
rules. There are four, and each one matches something you have seen in
real life:

- An `Event` is a starting pistol. Runners wait on the line; one shot
  releases all of them at once.
- A `Queue` is a conveyor belt. Producers put items on, consumers take
  them off, oldest first. A belt with a size limit makes producers wait
  when it is full.
- A `Lock` is a bathroom key. One person holds it; everyone else
  queues in the order they arrived.
- A `Semaphore` is a car park with a fixed number of spaces. Cars
  beyond the limit wait at the barrier until someone leaves.

## Words to Know

- A sync primitive (short for synchronisation primitive) is a small
  building block that helps tasks take turns and wait for each other.
- A producer is a task that makes things; a consumer is a task that
  uses them up.
- Concurrency means several jobs being in progress at the same time.
- FIFO stands for "first in, first out": whoever arrived first is
  served first, like a fair queue at a shop.
- Back-pressure is a slow consumer pushing back on a fast producer:
  when the belt is full, the producer has to wait.

## Try It

The starting pistol:

```python
from pynet.loop import Event, run, sleep, spawn


async def runner(name: str, pistol: Event) -> None:
    print(name, "is on the line")
    await pistol.wait()
    print(name, "is off!")


async def main() -> None:
    pistol = Event()
    runners = [spawn(runner(name, pistol)) for name in ("Ana", "Ben", "Cal")]
    await sleep(0.1)
    print("BANG")
    pistol.set()
    for task in runners:
        await task


run(main())
```

Output:

```
Ana is on the line
Ben is on the line
Cal is on the line
BANG
Ana is off!
Ben is off!
Cal is off!
```

A conveyor belt with room for two items, and a car park with two
spaces:

```python
from pynet.loop import Queue, Semaphore, gather, run, sleep


async def main() -> None:
    belt: Queue[int] = Queue(maxsize=2)
    spaces = Semaphore(2)

    async def producer() -> None:
        for n in range(5):
            await belt.put(n)  # waits when the belt is full

    async def consumer() -> None:
        for _ in range(5):
            async with spaces:  # at most 2 inside at once
                print("got", await belt.get())
                await sleep(0.1)

    await gather(producer(), consumer())


run(main())
```

Output:

```
got 0
got 1
got 2
got 3
got 4
```

The producer is much faster than the consumer, but the belt never holds
more than two items: `put` waits until there is room.

## How It Works

Every primitive keeps a line of waiting [futures](tasks-and-await.md)
in a `deque` (Python's double-ended queue, quick to add to and take
from at either end). When a task must wait, it makes a future, joins
the line and `await`s it. When the resource frees up, the task giving
it back fills in the first future in line and hands the key (or space,
or item) straight over, so nobody can sneak in front.

```
 acquire() -- key taken --> [ waiter1 ][ waiter2 ][ waiter3 ]
 release()  ---------------> waiter1 gets the key (still "locked")
```

- `Event`: `set()` wakes every waiter, and `clear()` puts the pistol
  back so it can be fired again.
- `Queue`: `get` waits for an item and `put` waits for room (only if
  the queue has a `maxsize`). `get_nowait` and `put_nowait` never wait;
  they raise `QueueEmpty` or `QueueFull` instead.
- `Lock`: waiters get the key in the order they asked (FIFO). Giving
  back a key nobody holds raises `RuntimeError`.
- `Semaphore`: never lets more than its limit in. Releasing more times
  than you acquired raises `ValueError`.

### The Tricky Part: Cancellation

A waiting task can be [cancelled](cancellation-and-timeouts.md), and
that needs care:

- A waiter cancelled while still in line is simply removed.
- A waiter cancelled after it was handed the key must pass the key on
  to the next in line. Otherwise the key would be lost, and everyone
  behind would wait for ever. In the same way, `Queue.get()` puts a
  handed-over item back at the front of the belt.

## Why Does This Matter?

Even with one thread, tasks can trip over each other at every `await`.
These four tools cover most of the ways they need to cooperate:

- `Event`: "start when I say go", or "tell everyone shutdown began".
- `Queue`: passing messages between tasks. The size-limited kind gives
  back-pressure, so a fast producer cannot flood a slow consumer.
- `Lock`: protecting a shared thing that several awaits must update
  together.
- `Semaphore`: limiting concurrency (how many things happen at once).
  [PyScheduler](https://robcox2910.github.io/pyscheduler/), another
  project in this series, uses one to cap how much work it does at
  once.

## What We Test

- An event wakes every waiter; `clear` re-arms it; cancelled waiters
  leave quietly.
- `get` waits for `put`; a full bounded queue makes `put` wait;
  `get_nowait` and `put_nowait` raise `QueueEmpty` / `QueueFull`.
- A cancelled getter after an item was assigned does not lose the item.
- Locks are FIFO; releasing an unlocked lock raises `RuntimeError`.
- A semaphore never lets more than its limit in; over-releasing raises
  `ValueError`.
- A cancelled waiter never steals a slot, and one cancelled after being
  handed a slot or lock passes it on.

## What's Next

Some jobs block and cannot be split up. Send them to a helper with
[Worker Threads](threads.md).
