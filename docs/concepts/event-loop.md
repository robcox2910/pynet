---
title: "Build your own event loop in Python: one waiter, many tables"
description: "What an event loop is, explained with a restaurant waiter: a ready line, kitchen timers and waiting without wasting effort, with runnable Python."
---

# The Event Loop

## The Waiter

Picture a restaurant with one waiter and many tables. The waiter does
not stand beside one table until the meal is over. Instead, they go
round and round in a simple routine:

1. Do every small job that is ready (bring water, take an order).
2. Check the kitchen timers to see which one rings next.
3. If nothing is ready, stand still and wait until a timer rings or a
   customer waves. They never run in circles checking for nothing.

The event loop is that waiter. One worker, many jobs, and no wasted
effort. This is the start of Path 2, where we build real networking
machinery, so the rest of the path leans on this page.

## Words to Know

- A program is the thing you run. A thread is one line of work inside a
  running program. Our loop does everything on a single thread, like
  one waiter.
- A callback is a function you hand over to be called later, like an
  order slip the waiter will act on when its turn comes.
- A timer is a callback with a time attached: "call this in 0.2
  seconds".
- A turn is one trip round the waiter's routine. The loop takes turn
  after turn until you tell it to stop.
- `select` is the operating system's way of saying "wake me when one of
  these connections has something for me, or when this much time has
  passed". The operating system is the program that runs your computer
  and shares it out between every other program. `select` lets the
  waiter stand still instead of running in circles.

## Try It

```python
from pynet.loop import EventLoop

loop = EventLoop()
loop.call_later(0.2, lambda: print("timer rang"))
loop.call_later(0.3, loop.stop)
loop.call_soon(lambda: print("first job"))
loop.call_soon(lambda: print("second job"))
loop.run_forever()
loop.close()
```

Output:

```
first job
second job
timer rang
```

`lambda: print("first job")` is a tiny function with no name. We set
the timers first, but the two `call_soon` jobs still run first, because
they are ready now and the timers are not. `loop.stop` is a callback
too: when its timer rings, `run_forever` returns. `close()` tidies the
loop away when we are done with it.

## How It Works

Each turn, the loop's `run_once()` does four things:

```
        +------------------------------------------+
        |                 run_once()               |
        |                                          |
        |  1. how long until something is due?     |
        |         next_timeout()                   |
        |  2. wait that long (select)              |
        |  3. move rung timers onto the ready line |
        |  4. run the jobs that were ready at the  |
        |     start of this turn                   |
        +------------------------------------------+
              ^ ready line (call_soon)   ^ timers (call_later)
```

`run_forever()` just calls `run_once()` again and again until something
calls `stop()`.

### The Rules of the Waiter

- `call_soon(cb)` puts a job on the ready line. Jobs run first come,
  first served.
- Jobs added during a turn wait for the next turn, so one busy job
  that keeps adding more jobs cannot starve the rest.
- If a job fails with an error, the loop reports it and carries on with
  the next job. It reports to your own error handler if you gave it
  one, otherwise to the `pynet.loop` logger (Python's standard way of
  writing messages about what a program is doing). If your handler
  itself breaks while reporting, both errors go to the logger instead.
  A broken handler never stops the loop.
- With nothing to do, the waiter waits. `next_timeout()` returns `None`,
  which means "wait as long as it takes", so the loop sleeps inside
  `select` instead of spinning round in circles (busy-looping) and
  wasting the computer's effort.
- Once a loop is closed, scheduling another job on it raises
  `RuntimeError`.

### How `select` Waits

The loop does not call `select` directly. It uses Python's `selectors`
module, which picks the best waiting tool your operating system has
(`epoll` on Linux, `kqueue` on macOS). They all do the same job, so
these pages call it `select` for short. Step 2 asks it to wait for at
most `next_timeout()` seconds: the time until the soonest timer, `0`
when jobs are already waiting, or no limit at all when there is
nothing to do.

## Why Does This Matter?

A network program spends most of its life waiting: for a reply, for a
timer, for someone to connect. An event loop lets one thread juggle
hundreds of those waits at once, with no locks to get wrong, because
only one job ever runs at a time. Python's own `asyncio`, Node.js and
most chat and game servers work this way. Use the loop whenever many
things must make progress at once (connections, timeouts, messages)
but you want a single thread.

## What We Test

- Callbacks run in the order they were scheduled.
- Jobs added in the middle of a turn wait for the next turn.
- Errors are reported and never stop the loop, even when the custom
  error handler raises (both errors are then logged).
- `next_timeout()` is `None` when idle, and `0` when work is ready.
- Scheduling on a closed loop raises `RuntimeError`.

## What's Next

Learn how the waiter keeps track of time: [Timers](timers.md).
