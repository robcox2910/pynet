---
title: "Build your own tasks and await in Python: bookmarks in recipes"
description: "How async def and await really work: coroutines, futures and tasks built from scratch on our own event loop, explained with cooking and bookmarks."
---

# Tasks and Await

## Bookmarks in Recipes

Imagine cooking three recipes at once with only one pair of hands. You
start the soup, and when it says "simmer for 20 minutes" you put a
bookmark in the page, pick up the cake recipe, and mix the batter. When
the soup timer rings, you go back to the soup book, open it at the
bookmark, and carry on from exactly that line.

That is what `async def` and `await` do. Each `await` is a bookmark.
The [event loop](event-loop.md) (our waiter) lets many cooks share one
kitchen, and none of them ever stands around waiting while there is
something else to do.

## Words to Know

- A coroutine is a recipe that can be paused. You write one with
  `async def`. Calling it does not run it yet; it hands you the recipe,
  ready to start.
- `await` means "pause here until this is ready, and let someone else
  cook meanwhile". It is the bookmark.
- A `Future` is an empty box with a ticket. Someone promises to fill it
  later with a result, an error, or "cancelled".
- A `Task` is the cook who keeps one recipe moving. It reads until the
  next bookmark, waits for that step to be ready, and opens the book
  again right where it left off. A task is also a `Future`: its box is
  filled with whatever the recipe finally returns.
- An exception is Python's word for an error that has been raised.
- Cancelling a task means telling it to stop before it has finished.

## Try It

```python
import time

from pynet.loop import run, sleep, spawn


async def cook(dish: str, minutes: float) -> str:
    print("start", dish)
    await sleep(minutes)  # bookmark: come back when the timer rings
    print("finish", dish)
    return f"{dish} ready"


async def main() -> list[str]:
    start = time.monotonic()
    soup = spawn(cook("soup", 0.2))
    cake = spawn(cook("cake", 0.1))
    results = [await soup, await cake]
    print(f"took about {time.monotonic() - start:.1f} seconds")
    return results


print(run(main()))
```

Output:

```
start soup
start cake
finish cake
finish soup
took about 0.2 seconds
['soup ready', 'cake ready']
```

The soup takes 0.2 seconds and the cake 0.1, yet the whole thing takes
about 0.2 seconds, because both cook at once. The cake finishes first,
but the results still come back in the order we awaited them.

Testing something slow? Pass a fake clock that winds itself (see
[Timers](timers.md)) and nothing really waits:

```python
from pynet.loop import run, sleep
from pynet.loop.testing import FakeClock


async def nap() -> str:
    await sleep(1000)  # 1000 pretend seconds
    return "rested"


print(run(nap(), clock=FakeClock(autojump=True)))
```

Output (straight away):

```
rested
```

## How It Works

### The Pieces

- `run(main())` builds a fresh loop, runs `main` to the end, cancels
  any tasks still going, closes the loop, and hands back the result.
- `spawn(coro)` starts another cook in the same kitchen and gives you
  its `Task`.
- `sleep(seconds)` means "set a kitchen timer and bookmark here".
- A `Future` can carry a note, added with `add_done_callback`, that
  says "tell me when you are filled". The loop delivers the note on its
  next turn, never in the middle of whoever filled the box.
- `get_running_loop()` gives you the loop you are running on (it
  raises an error outside one), and `current_task()` gives you the task
  you are inside.

### The Yield-a-Future Trick, Step by Step

There is no magic in `await`. Underneath, a coroutine is a generator: a
function that can hand a value out with `yield`, pause, and be resumed
later. `await future` runs the future's `__await__` method, which looks
like this:

```python
def __await__(self):
    if not self.done():
        yield self          # (1) hand the box up to the Task
    return self.result()    # (4) open it once it is filled
```

Here is what happens when a task meets `await sleep(1)`:

```
   Task._step()                     coroutine                   loop
   ------------                     ---------                   ----
   coro.send(None) ---------------> runs until `await fut`
                                    __await__: yield fut  (1)
   gets fut <----------------------
   fut.add_done_callback(wakeup) (2)
   returns: the cook is free
                                                        ...1 second...
                                                        timer: fut.set_result(None)
                                                        next turn: wakeup(fut) (3)
   Task._step()
   coro.send(None) ---------------> resumes after the yield
                                    return fut.result()   (4)
                                    ... carries on to the next await
```

1. The coroutine yields the `Future` itself. That is the bookmark.
2. The task asks the `Future` to call it back when it is filled.
3. The loop delivers that callback on a later turn, so the task steps
   again.
4. The coroutine wakes up inside `__await__` and returns the result (or
   raises the stored exception) right at the `await` line.

When a coroutine finishes, Python raises `StopIteration(value)`. The
task catches it and puts `value` in its own box. If the coroutine
raises an exception, the task stores that instead.

Only our own futures can be yielded. If you `await` something from
`asyncio` (Python's built-in event loop), the task throws a `TypeError`
saying "only pynet Futures can be awaited" back into your coroutine, so
the mistake shows up at once.

Asking a future for its `result()` before it is filled raises
`InvalidStateError`: you cannot open an empty box.

### Cancelling

`task.cancel()` is someone shouting "stop that recipe!":

- If the task is waiting on a future, that future is cancelled, so the
  `await` line raises `Cancelled`. `finally` blocks still run, so the
  cook can tidy up.
- `Cancelled` is a `BaseException`, so an everyday `except Exception`
  does not catch it by accident.
- A coroutine may catch `Cancelled` and return anyway. Then the task
  finishes normally with that result.
- `cancelling()` counts how many cancel requests are still waiting, and
  `uncancel()` takes one back. Timeouts use this to tell their own
  cancels apart from anyone else's (see the next page).

### Errors Nobody Saw

If a task fails and nobody ever awaits it or asks for its exception,
the error is not lost. When Python throws the task away (garbage
collection), the loop reports `"Future exception was never retrieved"`
to its error handler (by default, the `pynet.loop` logger).

## Why Does This Matter?

Without tasks, a program that waits on several things at once (network
replies, timers, child processes) turns into a tangle of callbacks
calling callbacks. With tasks, each job reads as plain, top-to-bottom
code with `await` wherever it might have to wait. Python's `asyncio`
works the same way, and after this page its `Task` and `Future` hold no
secrets.

## What We Test

- `run` returns main's result, re-raises its exception, and closes the
  loop.
- Two `sleep(0.1)` tasks finish together in under 0.2 seconds.
- An autojump `FakeClock` makes `sleep(1000)` instant.
- Done callbacks run on a later turn, never straight away.
- `result()` on a future that is not filled yet raises
  `InvalidStateError`.
- Awaiting something from another library raises a `TypeError` that
  mentions asyncio.
- `get_running_loop()` raises outside a loop; `current_task()` works
  inside.
- Cancelling throws `Cancelled` at the `await` and runs `finally`;
  `cancelling()`/`uncancel()` count requests.
- Leftover tasks are cancelled when `run` ends.
- An unretrieved task exception is reported once it is collected.

## What's Next

Learn how to stop a task that takes too long, and how to wait for many
tasks at once: [Cancellation and Timeouts](cancellation-and-timeouts.md).
