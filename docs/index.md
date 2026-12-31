---
title: "Build your own networking library in Python"
description: "Networking built from scratch in Python: DNS, TCP, UDP, HTTP, WebSockets, TLS and an event loop, explained simply with working code."
---

# PyNet: Build Your Own Networking Library in Python

Networking is telephones for computers. When you visit a website, send
a message or play an online game, your computer dials another computer,
they talk back and forth, and then they hang up. PyNet builds the tools
for making those calls from scratch, one small piece at a time.

## What You'll Learn

- How a web address is taken apart, and how DNS turns a name into a
  number your computer can dial.
- How HTTP, TCP, UDP, WebSocket, email and file transfer work, using
  small simulations you can read in a few minutes.
- How an event loop lets one program juggle hundreds of connections
  and timers at once, built from scratch.
- How real programs send whole messages over real sockets, notice when
  the other side has gone silent, and redial when the line drops.
- How a real WebSocket server talks to a web browser.

## Where to Start

1. Build one yourself first with the
   [step-by-step tutorial](tutorial.md): registered mail for computers,
   with packets, checksums, receipts and resending, in about 100 lines
   of plain Python.
2. Then read the first concept page, [URLs](concepts/urls.md).
3. Then follow the menu in order. Every page ends with a "What's Next"
   link to the next one.

## Install

You need Python 3.14 or newer. The real-networking pages also need
macOS or Linux, because they use signals and process groups from those
systems.

```bash
pip install fromscratch-pynet
```

`pip` is Python's tool for installing packages, and it comes with
Python. Then type `pynet` in a terminal for a short demo that takes a
URL apart and looks up `localhost` (your own computer).

Or get the whole series at once with `pip install fromscratch-pystack`.

To read the code, run the tests or try the examples, clone the
[GitHub repository](https://github.com/robcox2910/pynet) and use
[uv](https://docs.astral.sh/uv/getting-started/installation/) (a tool
that installs Python packages for a project): run `uv sync --all-extras`
in the folder, then `uv run pytest`.

## The Big Ideas

### Sockets: The Telephone

A socket is like a telephone handset. You create one, connect it to
another computer, send data through it, and close it when you are done.

### TCP: Registered Mail

TCP (Transmission Control Protocol) is like registered mail: data
travels in small pieces called packets, every packet is numbered, the
receiver confirms each one, and missing packets are sent again. It is
reliable, but all that tracking takes extra work.

### DNS: The Phone Book

You remember a name like `example.com`, not the number your computer
really connects to, which looks something like `203.0.113.7` (a
made-up example). DNS (Domain Name System) is the phone book that
translates human-friendly names into computer-friendly numbers called
IP addresses (Internet Protocol addresses).

### URLs: The Address on the Envelope

A URL like `https://example.com:443/about?page=2` has many parts: the
scheme (https), the host (example.com), the port (443), the path
(/about), and the query (?page=2). PyNet takes all of these apart.

### HTTP Client: Writing and Posting Letters

An HTTP client writes a request letter (GET, POST, and so on), sends it
to a server, and reads the reply. HTTP (Hypertext Transfer Protocol) is
the language web browsers and web servers speak. This is what `curl`,
`wget` and Python's `requests` library do under the hood.

### The Event Loop: One Waiter, Many Tables

A restaurant with one waiter can still serve every table, as long as
the waiter never stands around waiting at one of them. The event loop
is that waiter, and the whole of Path 2 is built on it.

## Two Learning Paths

PyNet has two paths. Each page ends with a "What's Next" link to the
next page on its path.

### Path 1: How the Protocols Work

These pages show how each protocol works, mostly with small
simulations: plain Python objects that act out the messages, with no
real network needed. Start here.

| Step | Page | Analogy | What It Does |
|------|------|---------|--------------|
| 1 | [URLs](concepts/urls.md) | Reading an address | Break apart `http://host:port/path?query` |
| 2 | [DNS](concepts/dns.md) | Phone book lookup | Translate `example.com` into its IP address |
| 3 | [HTTP Client](concepts/http-client.md) | Letter writing | Build requests, read responses |
| 4 | [JSON Client](concepts/json-client.md) | Structured letters | Talk to web APIs with JSON |
| 5 | [TCP](concepts/tcp.md) | Registered mail | Reliable, ordered delivery with a three-way handshake |
| 6 | [UDP](concepts/udp.md) | Shouting across a room | Fast, fire-and-forget datagrams |
| 7 | [WebSocket](concepts/websocket.md) | Phone call | A two-way connection that starts as an HTTP request |
| 8 | [SMTP](concepts/smtp.md) | Writing a postcard | Send email with the SMTP command sequence |
| 9 | [FTP](concepts/ftp.md) | Sending packages | Transfer files with login, list, retrieve, store |
| 10 | [Ping (ICMP)](concepts/ping.md) | Knocking on the door | Check if a host is reachable and time the round trip |
| 11 | [Base64](concepts/base64.md) | Photos in an email | Turn binary data into safe text |
| 12 | [TLS Handshake](concepts/tls.md) | Secret handshake | Agree on how to encrypt a connection |

### Path 2: Real Networking

These pages build the machinery to make networking work for real, with
a from-scratch event loop and real sockets on your own computer. They
are harder, so take your time: each one starts with an everyday
picture and explains every new word. Three of them have a matching page
on Path 1, shown in the last column, if you want to compare the
simulation with the real thing.

| Step | Page | Analogy | Compare with (Path 1) |
|------|------|---------|-----------------------|
| 1 | [The Event Loop](concepts/event-loop.md) | One waiter, many tables | |
| 2 | [Timers](concepts/timers.md) | Kitchen timers | |
| 3 | [Tasks and Await](concepts/tasks-and-await.md) | Bookmarks in recipes | |
| 4 | [Cancellation and Timeouts](concepts/cancellation-and-timeouts.md) | The referee's whistle | |
| 5 | [Sync Primitives](concepts/sync-primitives.md) | Pistol, conveyor belt, key and car park | |
| 6 | [Worker Threads](concepts/threads.md) | A kitchen helper | |
| 7 | [The Self-Pipe Trick](concepts/self-pipe-trick.md) | A doorbell for the waiter | |
| 8 | [Subprocesses](concepts/subprocesses.md) | Helpers and baby monitors | |
| 9 | [Streams](concepts/streams.md) | Water pipes with a tap | [TCP](concepts/tcp.md) |
| 10 | [Framing](concepts/framing.md) | The page count on the envelope | |
| 11 | [Messaging](concepts/messaging.md) | Walkie-talkies with call signs | |
| 12 | [Heartbeats](concepts/heartbeats-and-reconnect.md) | "Are you still there?" | |
| 13 | [Reconnecting](concepts/reconnecting.md) | Calling back politely | |
| 14 | [HTTP Messages](concepts/http-messages.md) | The sorting room | [HTTP Client](concepts/http-client.md) |
| 15 | [WebSocket, For Real](concepts/websocket-real.md) | The phone call, for real | [WebSocket](concepts/websocket.md) |
| 16 | [WebSocket Frames](concepts/websocket-frames.md) | Envelopes for words | |
| 17 | [Our Loop vs asyncio](concepts/our-loop-vs-asyncio.md) | Go-kart and factory car | |

Runnable examples live in the `examples/` folder of the
[GitHub repository](https://github.com/robcox2910/pynet): an echo
server, a job runner, a chat room, a heartbeat demo and a WebSocket
echo server.

For how PyNet's tests check its rules on lots of made-up inputs,
see [Property Testing](property-testing.md).

This project is part of the [From scratch in Python](https://robcox2910.github.io/) series.
