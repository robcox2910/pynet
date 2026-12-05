---
title: "Build your own subprocess runner in Python: helpers and baby monitors"
description: "How an event loop runs other programs at the same time: pipes for their output, a SIGCHLD baby monitor for when they finish, and stopping a whole process group."
---

# Subprocesses

## Helpers and Baby Monitors

The [event loop](event-loop.md) is a busy waiter. Some jobs are far too
big for the waiter, like baking a wedding cake or washing every dish in
the building. So the waiter hires helpers: separate programs that do a
whole job by themselves.

- You hand each helper a job card: the command to run, such as
  `["echo", "hi"]`.
- Helpers talk back through pipes: one for what you tell them, one for
  what they say, and one for their complaints.
- You do not keep popping your head round the door asking "finished
  yet?". Each helper's room has a baby monitor. When a helper finishes,
  the monitor crackles, and you go and collect their result: a number
  that says how it went.

The monitor only says "one of the children needs you", never which
one, so you check each room you are responsible for.

## Words to Know

- A process is a running program. Your Python program is one process;
  each helper it starts is another.
- A subprocess (or child process) is a process started by your program.
  Your program is its parent. Each process has a number, its pid
  (process id).
- The kernel is the core of the operating system. It starts and stops
  processes and carries bytes through pipes.
- A pipe is a one-way tube for bytes. Every process has three standard
  ones: `stdin` (what it reads, normally your typing), `stdout` (what
  it prints) and `stderr` (where it prints errors).
- EOF (end of file) is how a reader learns that the writer has
  finished and closed its end. Reading at EOF gives back no bytes.
- An exit code is the number a process leaves behind when it finishes:
  `0` for "all good", another number for "something went wrong".
- A signal is a short poke from the kernel to a process, with a name
  like `SIGKILL` ("stop now") or `SIGTERM` ("please stop"). If a helper
  was stopped by a signal, our exit code is minus that signal's number,
  so `SIGKILL` (number 9) gives `-9`.
- `SIGCHLD` is the signal the kernel sends a parent when one of its
  children finishes. It is our baby monitor.
- Reaping is collecting a finished child's exit code with the
  `waitpid` system call (a request a program makes to the kernel), so
  the kernel can forget it.
- A process group is a family of processes the kernel can signal all at
  once. A session is a bigger family of groups.

## Try It

```python
from pynet.loop import run, wait_for
from pynet.process import create_process


async def main() -> None:
    helper = await create_process(["sh", "-c", "echo hello; exit 3"])
    print(await helper.stdout.read())  # everything it said
    print(await wait_for(helper.wait(), 5))  # its exit code
    helper.close()

    sleepy = await create_process(["sleep", "30"], stdout=False, stderr=False)
    sleepy.kill_group()  # stop it (and anything it started) now
    print(await wait_for(sleepy.wait(), 5))


run(main())
```

Output:

```
b'hello\n'
3
-9
```

`sh -c "..."` asks the shell to run a little script. Ours prints
`hello` and finishes with exit code 3. The second helper would sleep
for 30 seconds, but we stop it at once, and its exit code `-9` says it
was killed by `SIGKILL`.

For a bigger example, `examples/job_runner.py` starts three jobs at
once, prints every line they write with the job's name in front, kills
the slow one's whole group when it runs out of time, and reports exit
codes and timings: `uv run python examples/job_runner.py`. One run
printed (your timings will differ slightly):

```
[greet] hello
[grumble] (stderr) something went wrong
[slowpoke] starting a long nap
[greet] world

    greet: exit 0 after 0.21s (finished)
  grumble: exit 2 after 0.00s (finished)
 slowpoke: exit -9 after 1.00s (timed out, group killed)
all jobs done in 1.02s
```

## How It Works

```
 your task                  child watcher                       kernel
 ---------                  -------------                       ------
 create_process(args) --> register(pid, loop, on_exit)
   (Popen + our pipes)      + one immediate waitpid check
 await process.wait()                                    helper exits ->
   ...loop serves                                        SIGCHLD
   other tasks...           C signal handler writes a byte
                            to the bell (set_wakeup_fd)
                            night-nurse thread wakes:
                              for each tracked pid:
                                waitpid(pid, WNOHANG)
                            loop.call_soon_threadsafe(on_exit)
 wait() returns the code <-- on_exit(code) runs on the loop
```

### Starting a Helper

- `create_process(args)` starts the program with Python's
  `subprocess.Popen` and returns straight away. By default you get
  pipes for `stdout` and `stderr` (pass `stdin=True` for one you can
  write to). Each pipe is an ordinary [stream](streams.md), so
  listening to a chatty helper never freezes the waiter.
- `cwd=` and `env=` choose the folder it runs in and its environment
  variables. A program that does not exist raises `FileNotFoundError`.
- We make the pipes ourselves with `os.pipe()`, give the child its
  ends, then close our copies of those ends. File descriptors from
  `os.pipe()` are not inheritable (a new child does not get a copy
  unless we hand it over), so when three helpers start at once, none of
  them grabs another's pipe by accident. That matters, because a pipe
  only reaches EOF once every copy of its writing end is closed.

### The Baby Monitor

- The child watcher listens for `SIGCHLD`. A signal can interrupt any
  line of main-thread code, even one holding a lock, so our signal
  handling does no real work. Instead, `signal.set_wakeup_fd` makes
  Python's built-in (C-level) handler write a byte to a socketpair the
  instant the signal arrives: the [self-pipe trick](self-pipe-trick.md)
  again.
- A Python-level handler alone would not be enough. It only runs
  between Python instructions, so a signal that lands just as the main
  loop goes to sleep in `select` would not be heard until something
  else woke it.
- A small daemon thread (the "night nurse") sleeps on that bell. When
  it rings, it checks each child it is tracking with
  `waitpid(pid, WNOHANG)` ("has this one finished? do not wait if
  not"), under a `threading.Lock`. For each finished child it passes
  the exit code to the right loop with `call_soon_threadsafe`.
- If some other code had set a wakeup fd before us, the nurse passes
  the signal bytes on to it, and `uninstall()` puts back whatever
  handler and wakeup fd were there before.

### Only Our Children

- The watcher calls `waitpid(pid, WNOHANG)` for each pid it tracks,
  never `waitpid(-1)` (which would reap any child at all). So a
  `subprocess.run()` elsewhere in your program still gets to wait for
  its own child.
- We never call `Popen.wait()` or `Popen.poll()`. The watcher reaps the
  child and sets `popen.returncode` itself, at the very moment of
  reaping, so it is recorded even if the loop closes first, and the
  `Popen` object stays quiet when it is thrown away.

### Safety Nets

- Right after a child is registered, we check it once, in case it
  finished before we were listening.
- While a loop has live children, it also checks them itself every
  `CHILD_POLL_INTERVAL` (1 second), in case a signal goes missing. The
  check stops as soon as the last child is gone, so an idle loop still
  sleeps.
- `wait()` can be called several times and always gives the same code.
  A `wait()` that times out does not spoil the next one.

### Which Thread?

Only the main thread may set signal handlers, so `run()` on the main
thread installs the watcher for you. After that, loops in other threads
can start processes too. Without a watcher, `create_process` raises a
`RuntimeError` that says how to install one.

### Stopping a Whole Group

- By default each helper starts in a new session, so it leads its own
  process group. `kill_group()` sends a signal (`SIGKILL` unless you
  choose another) to the whole group: the helper and anything it
  started.
- That matters. In `sh -c "sleep 30 & echo hi; wait"`, killing only
  `sh` leaves `sleep` holding the stdout pipe open, so your read would
  wait 30 seconds for EOF.
- It still works after the helper itself has finished. In
  `sh -c "sleep 30 & echo hi"` the shell exits at once, but its `sleep`
  lives on in the group, and `kill_group()` stops it.
- `kill()`, `terminate()` and `send_signal()` do nothing once the child
  has been reaped, so they can never hit a stranger that has been given
  the same pid since. `kill_group()` is the one exception, on purpose:
  leftovers in the group are exactly what it is for. The kernel never
  hands out a group's number again while anyone in that group is
  alive, so the leftovers are always what it hits. Only if the group is
  already empty could the number (rarely) belong to a newcomer, so call
  `kill_group()` soon after the job, not hours later.
- `process.close()` closes any pipe still open (for example a `stderr`
  nobody read), throwing away unread output.

### How the Pros Do It

A signal plus `waitpid` is the classic Unix way, but signals are
awkward: there is only one `SIGCHLD` handler per program, and it does
not say which child finished. Newer kernels let you watch a process
like a file descriptor instead. On macOS (and the BSDs), `kqueue` has
`EVFILT_PROC` with `NOTE_EXIT`: you register a pid and are told when
that exact process exits. On Linux, `os.pidfd_open(pid)` returns a file
descriptor that becomes readable when the process exits, so you can
hand it straight to `add_reader`, with no signals and no helper thread.
`asyncio`, Trio and libuv use these where they can. We use `SIGCHLD`
because it works the same way on both systems and shows what the
kernel is really doing.

## Why Does This Matter?

Lots of programs need to run other programs: build tools, test
runners, a job scheduler that runs many commands at once. With
subprocesses on the loop you can run several at the same time, stream
each one's output as it arrives, and put a time limit on a command by
wrapping it in `timeout(...)` and calling `kill_group()` when it fires.

If you only need one short command and nothing else is happening, plain
`subprocess.run` is simpler.

## What We Test

- `echo hi` gives `b"hi\n"` and exit code `0`; `exit 3` gives `3`;
  stdout and stderr stay separate; `cat` echoes what we write to stdin.
- `cwd` and `env` reach the child; a missing program raises
  `FileNotFoundError`; no pipes are made when none are asked for.
- `kill()` gives `-SIGKILL` and `terminate()` gives `-SIGTERM`; signals
  after the child has been reaped do nothing.
- `sh -c "sleep 30 & echo hi; wait"`: after `kill_group()`, stdout
  reaches EOF and `wait()` returns within a short timeout.
- `sh -c "sleep 30 & echo hi"`: once the shell has exited,
  `kill_group()` still stops the leftover `sleep`, so stdout reaches
  EOF.
- Three `sleep 0.3` jobs run at the same time (well under 0.6 s).
- Several `wait()` calls get the same code, and a timed-out `wait()`
  does not spoil the next one.
- A loop in a background thread can start processes; without the
  watcher, `create_process` raises an error mentioning the child
  watcher; installing off the main thread raises.
- A plain `subprocess.Popen` child is left for `Popen.wait()`.
- With `SIGCHLD` switched off, the fallback poll still notices the
  exit; the poll stops once no children remain.
- `uninstall()` puts back the previous handler and wakeup fd, and the
  previous wakeup fd still hears its signals while we are installed.
- `StreamReader.close()` closes the fd and wakes a waiting read.

## What's Next

Helpers talk through pipes. Head to [Streams](streams.md) to see the
readers and writers that carry their output, and real network
connections too.
