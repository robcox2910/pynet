---
title: "Build your own worker threads in Python: a helper for slow errands"
description: "How an event loop runs blocking calls without freezing: a pool of worker threads, a doorbell to report back, and what happens on errors and cancels."
---

# Worker Threads

## Sending a Slow Errand to a Helper

The [event loop](event-loop.md) is a single waiter. Most jobs are
quick: take an order, carry a plate. But some jobs are slow and cannot
be broken up, like chopping a mountain of onions. If the waiter chops,
every table waits.

So the waiter hands the onions to a kitchen helper, goes back to the
tables, and when the helper finishes they ring a doorbell. The waiter
then collects the chopped onions and carries on.

## Words to Know

- A thread is one line of work inside a program. A program can have
  several threads running side by side. The loop lives on one; the
  helpers each get their own.
- A blocking call is a function that makes its thread stop and wait
  until it finishes, such as `time.sleep`, or `socket.getaddrinfo`
  (Python's built-in DNS lookup). While a blocking call runs on the
  loop's thread, nothing else on the loop can happen.
- A worker pool is a small team of helper threads that take jobs from
  a shared queue.
- A daemon thread is a background thread that does not keep the program
  alive by itself: when the main program ends, it ends too.

## Try It

```python
import time

from pynet.loop import gather, run, run_in_thread


async def main() -> None:
    start = time.monotonic()
    await gather(*(run_in_thread(time.sleep, 0.1) for _ in range(4)))
    print(f"4 blocking calls took {time.monotonic() - start:.2f}s")


run(main())
```

Output (the exact time varies a little from run to run):

```
4 blocking calls took 0.10s
```

Each `time.sleep(0.1)` blocks for 0.1 seconds. Run one after another
on the loop they would take 0.4 seconds and freeze everything else.
Sent to four helpers, they overlap, and the loop stays free.

## How It Works

```
 loop thread (waiter)                 worker threads (helpers)
 --------------------                 ------------------------
 await run_in_thread(fn)  --submit-->  [queue] --> helper runs fn()
 ...serves other tasks...                               |
 doorbell rings  <------ call_soon_threadsafe ----------+
 future filled, task resumes with result (or exception)
```

- `WorkerPool(max_workers=4)` owns our own daemon threads and a
  `queue.SimpleQueue` (a thread-safe queue from Python's standard
  library). Threads start only when they are first needed, up to the
  limit.
- `run_in_thread(fn, *args, **kwargs)` puts the job on the queue and
  awaits a [future](tasks-and-await.md) for the answer.
- When the helper finishes, it rings the doorbell with
  `call_soon_threadsafe`, the one loop method that is safe to call from
  another thread. The [next page](self-pipe-trick.md) shows how that
  doorbell works.
- An exception raised by `fn` is carried back and raised again in the
  waiting coroutine, so it is never lost. (A `StopIteration` comes
  back as a `RuntimeError`, because Python uses `StopIteration` to mean
  "this coroutine has finished", so it cannot travel through one as an
  ordinary error.)
- Cancelling the waiting task cancels the future. The thread still
  finishes, because Python cannot stop a thread in the middle of a job,
  but its result is thrown away.
- `loop.close()` shuts the pool down. It sends one "go home" message to
  each worker and then waits for them all (this waiting is called
  joining), so it never hangs. A result that arrives after the loop
  closed has nobody to go to and is dropped quietly.

## Why Does This Matter?

Lots of useful code blocks and has no async version: a DNS lookup with
`socket.getaddrinfo`, a database library, reading a big file. With
`run_in_thread`, the loop can use all of it without freezing. Our own
[streams](streams.md) look up host names this way.

Use it only for work that really blocks. Sockets and timers are better
handled by the loop itself (with `add_reader` and `call_later`), which
is cheaper than a thread.

## What We Test

- The value comes back; positional and keyword arguments are passed
  through.
- Exceptions are re-raised in the caller (even `StopIteration`, as
  `RuntimeError`).
- The function runs on a different thread from the loop.
- Four 0.1 s sleeps overlap (total well under 0.3 s).
- Other tasks keep ticking while a thread blocks.
- Cancelled or too-late results are dropped without noise.
- `shutdown(wait=True)` finishes queued jobs and joins every thread;
  submitting afterwards raises `RuntimeError`.

## What's Next

How does a helper in another thread wake a sleeping waiter? Find out in
[The Self-Pipe Trick](self-pipe-trick.md).
