---
title: "Build your own timers in Python: kitchen timers for an event loop"
description: "How an event loop runs code later: timers kept in a heap, cancelling, and a fake clock that makes slow tests instant, with runnable Python."
---

# Timers

## Kitchen Timers

A cook sets several kitchen timers: toast in 1 minute, eggs in 3. They
do not stare at the clock. They glance at whichever timer will ring
soonest, and do other work until then. If they change their mind about
the bread, they switch its timer off.

The [event loop](event-loop.md) works the same way. `call_later(delay,
cb)` sets a kitchen timer: "call `cb` in `delay` seconds".

## Words to Know

- A deadline is the moment a timer should ring.
- A heap is a way of keeping a pile of things so the smallest one is
  always on top. Our loop keeps its timers in a heap, so the soonest
  deadline is always on top and finding it is instant. Python has one
  built in, called `heapq`.
- A handle is what `call_later` gives back. It is like the knob on a
  kitchen timer: you use it to switch that timer off.
- A fake clock is a pretend clock that only moves when you move it.
  Tests use one so they never have to really wait.

## Try It

This loop uses a `FakeClock`, so we wind time forward by hand, one
second at a time. Nothing really waits.

```python
from pynet.loop import EventLoop
from pynet.loop.testing import FakeClock

clock = FakeClock()
loop = EventLoop(clock=clock)
loop.call_later(3, lambda: print("eggs are done"))
loop.call_later(1, lambda: print("toast is done"))
bread = loop.call_later(2, lambda: print("bread is done"))
bread.cancel()

for second in range(1, 4):
    clock.advance(1)
    print("time is now", loop.time())
    loop.run_once()
loop.close()
```

Output:

```
time is now 1.0
toast is done
time is now 2.0
time is now 3.0
eggs are done
```

We set the eggs first, but the toast rings first because its deadline
is sooner. The bread never rings, because we cancelled it.

## How It Works

```
 time -------------------------------------------------->
 now      +1s        +2s        +3s
  | toast    | bread     | eggs     |
  +-- top of the heap: toast (earliest deadline)
```

- Timers fire in deadline order. If two have the same deadline, the one
  set first goes first.
- `handle.cancel()` switches a timer off. The loop does not dig it out
  of the heap straight away. It just skips it when it reaches the top.
  This is called lazy deletion, and it keeps cancelling cheap.
- `call_at(when, cb)` uses an exact loop time instead of a delay;
  `call_later` adds the delay to `loop.time()` for you.
- `next_timeout()` counts down to the earliest timer, which is how the
  loop knows how long it may sleep.
- A timer never fires early.

### A Clock That Winds Itself

Real clocks make slow, flaky tests. With `FakeClock(autojump=True)` you
do not even wind the clock yourself: whenever everyone is just waiting
for a timer, the loop jumps the clock straight to the next timer and
fires it on that same turn. A 30-second wait then takes a few
microseconds.

"Just waiting" has to be true, though, or the clock would cheat:

- Before jumping, the loop looks for incoming bytes for a tiny real
  moment (`AUTOJUMP_GRACE`, 0.01 seconds), in case some are already on
  their way.
- While real work is still going on, such as a job on a helper thread
  or a child process that has not finished, it never jumps. Things that
  do such work tell the loop with `loop.add_busy_check(check)`. While
  any check says "busy", fake time just follows real time.

```python
import time

from pynet.loop import get_running_loop, run, run_in_thread, sleep, wait_for
from pynet.loop.testing import FakeClock


async def main() -> None:
    loop = get_running_loop()
    await sleep(30)  # nobody busy: jumps straight there
    print("after the nap:", loop.time())
    await wait_for(run_in_thread(time.sleep, 0.05), 5)  # a helper is busy: no jump
    print("helper done before the 5 s deadline:", loop.time() < 35)


run(main(), clock=FakeClock(autojump=True))
```

Output:

```
after the nap: 30.0
helper done before the 5 s deadline: True
```

This uses `async`, `await`, `run`, `sleep`, `wait_for` and
`run_in_thread`, which the next few pages explain. For now, the point
is the clock: the 30-second nap took no real time, but the helper's
real 0.05-second job was waited for properly.

```
  timers waiting, nothing else?       ->  jump to the next timer
  bytes arrive within the grace?      ->  handle them, no jump
  helper thread or child still busy?  ->  wait for it, clock ticks at real speed
```

## Why Does This Matter?

Almost everything in networking has a time limit: "give up if the
server has not answered in 5 seconds", "try again in 2 seconds", "send
a heartbeat every 5 seconds". Timers are how the loop does all of that
without starting a separate thread for every countdown. A heap keeps it
quick even with thousands of timers.

## What We Test

- A timer never fires early.
- Timers fire in deadline order; cancelled ones never fire.
- `next_timeout()` counts down to the earliest timer.
- An autojump clock waits `AUTOJUMP_GRACE` before jumping, and holds
  still while a busy check is true; a short helper-thread job, a short
  child process and a `localhost` lookup all finish inside a 5-second
  `wait_for` instead of timing out.

## What's Next

Now give the waiter bookmarks and promises to wait on:
[Tasks and Await](tasks-and-await.md).
