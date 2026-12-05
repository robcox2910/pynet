---
title: "Build your own timeouts in Python: the referee's whistle"
description: "How timeouts, wait_for and gather work on a hand-built event loop: cancelling a task when time runs out and waiting for many at once."
---

# Cancellation and Timeouts

## The Referee's Whistle

In a football match the referee carries a stopwatch. When time is up,
they blow the whistle and play stops, wherever the ball happens to be.
The players do not keep checking the clock themselves. They just play,
and the whistle interrupts them.

A timeout is that referee for one block of code. You say "this block
gets 5 seconds". If the block is still running when the stopwatch hits
zero, the referee stops it, and your program gets a `TimeoutError` it
can deal with.

A team captain is the other half of this page. `gather` sends several
players out at once, waits until they are all back, and hands you their
results in the order you named them.

## Words to Know

- A timeout is a time limit. When it runs out, the work is stopped.
- Cancelling a [task](tasks-and-await.md) makes `Cancelled` pop out of
  whatever `await` it is paused on, so it stops early.
- An awaitable is anything you can put after `await`: a coroutine, a
  task or a future.
- A context manager is something you use with a `with` block. It gets
  a say when the block starts and when it ends. An async context
  manager uses `async with`.

## Try It

```python
from pynet.loop import gather, run, sleep, timeout, wait_for


async def fetch(name: str, seconds: float) -> str:
    await sleep(seconds)
    return f"{name} done"


async def main() -> None:
    # Results come back in the order we asked, even though "slow" finishes last.
    print(await gather(fetch("slow", 0.2), fetch("fast", 0.1)))

    try:
        async with timeout(0.1):
            await fetch("too slow", 5)
    except TimeoutError:
        print("whistle!")

    print(await wait_for(fetch("quick", 0.01), 1))


run(main())
```

Output:

```
['slow done', 'fast done']
whistle!
quick done
```

## How It Works

### The Pieces

- `timeout(seconds)` is an async context manager:
  `async with timeout(5): ...`. `timeout(None)` means "no limit".
  Afterwards, `expired()` tells you whether the whistle blew.
- `wait_for(aw, seconds)` puts a timeout around one `await`. If `aw` is
  a task, it is cancelled when time runs out.
- `gather(*aws)` starts several awaitables together, waits for all of
  them, and returns their results in the order you listed them (which
  may differ from the order they finished in). Coroutines are wrapped
  in tasks; tasks and futures are used as they are.

### How the Whistle Works

When the stopwatch hits zero, the referee cancels the task. That makes
`Cancelled` pop out of the `await` the block is paused on. As the
`Cancelled` leaves the block, the referee swaps it for a plain
`TimeoutError`, so you can tell "ran out of time" apart from "someone
told me to stop".

```
  async with timeout(1):          loop                     Timeout
  ----------------------          ----                     -------
  __aenter__ --------------------------------------------> call_later(1, on_timeout)
  await sleep(100)  (paused)
                                  ...1 second...
                                  on_timeout() ----------> expired = True
                                                           task.cancel()   (count 0 -> 1)
  Cancelled pops out of await
  finally blocks run
  __aexit__(Cancelled) ----------------------------------> task.uncancel()  (count 1 -> 0)
                                                           0 left -> raise TimeoutError
```

The trick is the task's cancel counter. Every `task.cancel()` adds one;
`task.uncancel()` takes one back. When the timeout leaves its block it
takes back its own cancel. If the count is back where it was when the
block started, the `Cancelled` was the referee's, so it becomes a
`TimeoutError`. If anything is left over, somebody else also cancelled
the task. That is not the referee's business, so `Cancelled` carries
on upwards. This is why timeouts inside timeouts work: only the one
whose whistle blew turns its own `Cancelled` into a `TimeoutError`.

If the block finishes before the whistle, the referee's timer is simply
switched off. A whistle that somehow rings after the block has ended
does nothing at all.

### Gather: One Fouls Out, Everyone Goes Off

```
  gather(a, b, c)
     |
     +-- a ---------------- 1 --+
     +-- b ---- raises! -----+  |      return_exceptions=False:
     +-- c ----------- ...   |  |        cancel a and c, wait for them,
                             v  v        then raise b's error
                         gather wakes
```

- With `return_exceptions=False` (the default), the first error to
  happen is raised, after the other children are cancelled and have
  finished their `finally` blocks.
- With `return_exceptions=True`, errors are put in the result list
  instead of being raised. A child cancelled by someone else shows up
  as a `Cancelled` object.
- Cancelling the task that is waiting in `gather` cancels every child.
- `gather()` with nothing to gather returns `[]` straight away.
- Errors are never silently lost: if another child fails while gather
  is already raising, that extra error goes to the loop's error
  handler.

### Timeouts with a Fake Clock

In tests, pass `clock=FakeClock(autojump=True)` to `run`, and even a
100-second timeout finishes at once and behaves the same way every
time. As [Timers](timers.md) explains, the clock only jumps when
everyone is just waiting on timers. While a helper thread is running
(say a DNS lookup through `run_in_thread`) or a child process has not
exited, fake time ticks along with real time. So
`wait_for(run_in_thread(time.sleep, 0.05), 5)` finishes after about
0.05 pretend seconds instead of timing out at 5.

## Why Does This Matter?

On a network, the other side can go quiet for ever: a server crashes,
a cable is pulled, a reply gets lost. A program that waits without a
limit can hang for good. So whenever you wait on something outside your
control (a server reply, a DNS lookup, a child process), wrap it in
`timeout` or `wait_for`. Use `gather` when you need several answers and
can ask for them all at once, such as fetching three web pages
together: it takes as long as the slowest one, not all three added up.

## What We Test

- A long `sleep` inside a short `timeout` raises `TimeoutError` exactly
  at the limit; a quick block leaves normally; `timeout(None)` never
  fires.
- `finally` blocks inside a timed-out block still run.
- A cancel from outside stays `Cancelled`, not `TimeoutError`.
- Nested timeouts: the inner one firing raises only at the inner block,
  and the outer one firing raises only at the outer block.
- A timer that rings after the block finished does nothing.
- `wait_for` returns the value in time, times out when late, and
  cancels a late task.
- `gather` keeps argument order, runs children at the same time,
  returns `[]` for nothing, accepts tasks and futures, cancels siblings
  on the first error, collects errors with `return_exceptions=True`,
  cancels all children when it is cancelled, and reports secondary
  errors.

## What's Next

Tasks sometimes need to wait for each other, share things or take
turns: [Sync Primitives](sync-primitives.md).
