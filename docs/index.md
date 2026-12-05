---
title: "Build your own networking library in Python"
description: "Networking built from scratch in Python: DNS, TCP, UDP, HTTP, WebSockets, TLS and an event loop, explained simply with working code."
---

# PyNet: Build your own networking library in Python

## Telephones for Computers

When you want to talk to a friend who lives far away, you pick up a
**telephone**: dial their number, wait for them to answer, talk back
and forth, then hang up. Networking is the same thing for computers.

Every time you visit a website, send a message, or play an online
game, your computer is making a "phone call" to another computer
somewhere in the world. **PyNet** builds the tools for making those
calls from scratch.

## The Big Ideas

### 1. Sockets -- The Telephone

A **socket** is like a telephone handset. You create one, connect it
to another computer, send data through it, and close it when you're
done.

### 2. TCP -- Registered Mail

**TCP** (Transmission Control Protocol) is like registered mail: data
travels in small pieces called **packets**, every packet is numbered,
the receiver confirms each one, and missing packets are re-sent. It's
reliable but has some overhead (all that tracking).

### 3. DNS -- The Phone Book

You remember a name like `example.com`, not the number your computer
really connects to, which looks something like `203.0.113.7` (a made-up
example). **DNS** (Domain Name System) is the phone book that translates
human-friendly names into computer-friendly numbers called **IP
addresses** (Internet Protocol addresses).

### 4. URLs -- The Address on the Envelope

A URL like `https://example.com:443/about?page=2` has many parts:
the protocol (https), the host (example.com), the port (443), the
path (/about), and the query (?page=2). PyNet parses all of these.

### 5. HTTP Client -- Writing and Mailing Letters

An **HTTP client** writes a request letter (GET, POST, etc.), sends
it to a server, and reads the reply. HTTP (Hypertext Transfer Protocol)
is the language web browsers and web servers speak. This is what `curl`, `wget`,
and Python's `requests` library do under the hood.

## Our Building Blocks

| Concept | Analogy | What It Does |
|---------|---------|-------------|
| **[URL Parser](concepts/urls.md)** | Reading an address | Break apart `http://host:port/path?query` |
| **[DNS Resolver](concepts/dns.md)** | Phone book lookup | Translate `example.com` → its IP address |
| **[TCP Socket](concepts/streams.md)** | Telephone call | Connect, send, receive, close |
| **[HTTP Client](concepts/http-client.md)** | Letter writing | Build requests, read responses |
| **[JSON Client](concepts/json-client.md)** | Structured letters | Talk to web APIs with JSON |
| **[TCP](concepts/tcp.md)** | Registered mail | Reliable, ordered delivery with three-way handshake |
| **[UDP](concepts/udp.md)** | Shouting across a room | Fast, fire-and-forget datagrams |
| **[WebSocket](concepts/websocket.md)** | Phone call | Persistent two-way connection over HTTP upgrade |
| **[SMTP](concepts/smtp.md)** | Writing a postcard | Send email with the SMTP command sequence |
| **[FTP](concepts/ftp.md)** | Sending packages | Transfer files with login, list, retrieve, store |
| **[Ping (ICMP)](concepts/ping.md)** | Knocking on the door | Check if a host is reachable and measure the round-trip time |
| **[Base64](concepts/base64.md)** | Encoding photos for email | Convert binary data to safe ASCII text |
| **[TLS](concepts/tls.md)** | Secret handshake | Negotiate encrypted connections with cipher suites |
| **[Event Loop](concepts/event-loop.md)** | The waiter | Run callbacks and timers in one thread without spinning |
| **[Tasks and Await](concepts/tasks-and-await.md)** | Bookmarks in recipes | Pause one coroutine, run another, resume exactly where it left off |
| **[Cancellation and Timeouts](concepts/cancellation-and-timeouts.md)** | The referee's whistle | Stop a block when time runs out; gather many results at once |
| **[Sync Primitives](concepts/sync-primitives.md)** | Pistol, conveyor belt, key, car park | Event, Queue, Lock and Semaphore for coordinating tasks |
| **[Worker Threads](concepts/threads.md)** | Kitchen helper | Run blocking calls in threads without freezing the loop |
| **[Streams](concepts/streams.md)** | Water pipes with a tap | Non-blocking TCP and pipe readers/writers with backpressure |
| **[Subprocesses](concepts/subprocesses.md)** | Helpers and baby monitors | Run many commands at once, stream their output, notice exits, kill process groups |
| **[Framing](concepts/framing.md)** | Envelopes with the page count on the front | Length-prefixed messages so the reader knows where each one ends |
| **[Messaging](concepts/messaging.md)** | Walkie-talkies with call signs | Versioned message envelopes with ids, methods and binary attachments |
| **[Heartbeats and Reconnect](concepts/heartbeats-and-reconnect.md)** | "Are you still there?" on the phone | Ping on a timer, hang up when pongs go missing, and redial with backoff and jitter |
| **[Timers](concepts/timers.md)** | Kitchen timers | Run a callback later, in order, without a thread per timer |
| **[The Self-Pipe Trick](concepts/self-pipe-trick.md)** | Tapping the waiter's shoulder | Wake a sleeping loop from another thread |
| **[WebSocket, For Real](concepts/websocket-real.md)** | The phone call, for real | The RFC 6455 handshake, frames, and live connections |
| **[Our Loop vs asyncio](concepts/our-loop-vs-asyncio.md)** | Go-kart vs factory car | Side-by-side names, and what asyncio adds |

## Two Learning Paths

PyNet has two paths. Each page ends with a "Next Up" link to the next
page on its path.

### Path 1: How the Protocols Work

These pages show *how* each protocol works, mostly with small
simulations: plain Python objects that act out the messages, with no
real network needed. Start here.

1. [URLs](concepts/urls.md)
2. [DNS](concepts/dns.md)
3. [HTTP Client](concepts/http-client.md)
4. [JSON Client](concepts/json-client.md)
5. [TCP](concepts/tcp.md)
6. [UDP](concepts/udp.md)
7. [WebSocket](concepts/websocket.md)
8. [SMTP](concepts/smtp.md)
9. [FTP](concepts/ftp.md)
10. [Ping (ICMP)](concepts/ping.md)
11. [Base64](concepts/base64.md)
12. [TLS Handshake](concepts/tls.md)

### Path 2: Real Networking

These pages build the machinery to make networking work for real, with
a from-scratch event loop and real sockets. They are harder, so take
your time. Two of them have a matching page on Path 1, shown in the
last column, if you want to compare the simulation with the real thing.

| Step | Page | Compare with (Path 1) |
|------|------|-----------------------|
| 1 | [Event Loop](concepts/event-loop.md) | |
| 2 | [Timers](concepts/timers.md) | |
| 3 | [Tasks and Await](concepts/tasks-and-await.md) | |
| 4 | [Cancellation and Timeouts](concepts/cancellation-and-timeouts.md) | |
| 5 | [Sync Primitives](concepts/sync-primitives.md) | |
| 6 | [Worker Threads](concepts/threads.md) | |
| 7 | [The Self-Pipe Trick](concepts/self-pipe-trick.md) | |
| 8 | [Subprocesses](concepts/subprocesses.md) | |
| 9 | [Streams](concepts/streams.md) | [TCP](concepts/tcp.md) |
| 10 | [Framing](concepts/framing.md) | |
| 11 | [Messaging](concepts/messaging.md) | |
| 12 | [Heartbeats and Reconnect](concepts/heartbeats-and-reconnect.md) | |
| 13 | [WebSocket, For Real](concepts/websocket-real.md) | [WebSocket](concepts/websocket.md) |
| 14 | [Our Loop vs asyncio](concepts/our-loop-vs-asyncio.md) | |

Runnable examples live in the `examples/` folder of the
[GitHub repository](https://github.com/robcox2910/pynet): an echo
server, a job runner, a chat room, a heartbeat demo and a WebSocket echo
server.

## Install

```bash
pip install fromscratch-pynet
```

You need Python 3.14 or newer. The real-networking pages need macOS or
Linux, because they use signals and process groups from those systems. `pip` is Python's tool for
installing packages, and it comes with Python. Then type `pynet` in a
terminal for a short demo that takes a URL apart and looks up
`localhost`.

Or get the whole series at once with `pip install fromscratch-pystack`. To read the code or run the tests, clone it from [GitHub](https://github.com/robcox2910/pynet).

## Let's Start!

Want to build one yourself first? The
[step-by-step tutorial](tutorial.md) has you write registered mail for
computers, with packets, checksums, receipts and resending, in about 100
lines of plain Python.

Or head to [URLs](concepts/urls.md) to learn how web addresses are
built, or jump straight to the [Event Loop](concepts/event-loop.md) to
start the real-networking path.
