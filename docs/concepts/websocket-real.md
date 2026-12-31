---
title: "Build your own WebSocket server and client in Python, for real"
description: "A real WebSocket over real sockets: the HTTP upgrade handshake, the accept key, sending messages, hanging up with close codes, and talking to a browser."
---

# WebSocket, For Real

## The Phone Call, For Real

The [WebSocket](websocket.md) page on Path 1 pretended to make a phone
call. This one actually dials. Before anyone can chat, two things must
happen. The caller dials, with an ordinary web request that asks to
switch to WebSocket. Then the other side picks up, and proves it heard
the right caller. Only then does the line stay open, and either side
can talk whenever it likes until someone says goodbye.

The real code lives in the `pynet.ws` package. (`pynet.websocket` is
still the Path 1 simulation.)

## Words to Know

- HTTP is the language web browsers and web servers speak (see
  [HTTP Client](http-client.md)). Normally the browser asks, the server
  answers, and that is the end of it.
- A WebSocket is a connection that starts as an HTTP request and then
  stays open, so both sides can send messages at any time. Browsers
  have it built in.
- A handshake is the opening exchange that sets up a connection.
- A header is one `Name: value` line at the top of an HTTP message.
- A status code is the number in an HTTP reply that says how it went.
  `101 Switching Protocols` means "yes, let's switch to WebSocket";
  `400 Bad Request` means "I did not understand that".
- RFC 6455 is the official rule book for WebSocket. (An RFC is one of
  the documents that define how the internet works.)
- A hash, here SHA-1, turns any input into a short fingerprint. The
  same input always gives the same fingerprint, and you cannot work
  backwards from it. [Base64](base64.md) then turns the fingerprint's
  bytes into safe text.
- A close code is a number sent when hanging up that says why, such as
  `1000` for "all done".

## Try It

A server that shouts every message back in capitals, and a client that
talks to it:

```python
from pynet.loop import run
from pynet.ws import WebSocketClosed, connect_websocket, serve_websocket


async def shout(ws):
    """Send every text message back in capitals."""
    try:
        while True:
            await ws.send_text((await ws.recv()).upper())
    except WebSocketClosed as closed:
        print("server saw goodbye:", closed.code, closed.reason)


async def main():
    async with await serve_websocket(shout, "127.0.0.1", 0) as server:
        ws = await connect_websocket("127.0.0.1", server.port)
        await ws.send_text("hello")
        print(await ws.recv())
        await ws.close(1000, "bye")
        print("client closed:", ws.closed, ws.close_code)


run(main())
```

Output:

```
HELLO
server saw goodbye: 1000 bye
client closed: True 1000
```

You send whole messages with `send_text` or `send_bytes`, and `recv()`
hands you the next whole message: a `str` for text, `bytes` for binary.

## How It Works

### The Opening Handshake

```
Client                                         Server
  |  GET /chat HTTP/1.1                           |
  |  Upgrade: websocket                           |
  |  Connection: Upgrade                          |
  |  Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==  |
  |  Sec-WebSocket-Version: 13                    |
  | --------------------------------------------> |
  |                                               |
  |  HTTP/1.1 101 Switching Protocols             |
  |  Upgrade: websocket                           |
  |  Connection: Upgrade                          |
  |  Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
  | <-------------------------------------------- |
  |                                               |
  |======== from here on: WebSocket frames =======|
```

!!! note "One strict parser"
    `parse_http_head` reads both heads with PyNet's shared strict format,
    [`pynet.http1`](http-messages.md), and the two builders write theirs
    with its encoders. So an upgrade request with bare LFs, a folded line
    or a header name with a space in it is refused with `HandshakeError`.
    Anything after the first blank line (frame bytes that arrived early)
    is left alone, and repeated headers are joined with `", "`.

### The Accept Key: "Yes, It's Really You"

Why not just say "OK"? Because an old web server (or a cache in
between) might reply to anything. So the caller picks a random 16-byte
key and sends it in Base64. The server must glue a fixed string from
the rule book onto it (the GUID,
`258EAFA5-E914-47DA-95CA-C5AB0DC85B11`), hash the result with SHA-1,
and Base64 the hash. Only something that really understands WebSocket
would do that, so a matching accept value proves the right callee
picked up.

```
accept = base64( sha1( key + GUID ) )
```

You can do every step yourself, with no network:

```python
from pynet.ws import (
    client_handshake_request,
    compute_accept,
    generate_key,
    parse_http_head,
    server_handshake_response,
    validate_client_handshake,
)

# The RFC 6455 example: this exact key must give this exact accept value.
print(compute_accept("dGhlIHNhbXBsZSBub25jZQ=="))

# Caller dials...
key = generate_key()
request = client_handshake_request("example.com", "/chat", key)

# ...the server checks the call and picks up...
method, target, headers = parse_http_head(request)
client_key = validate_client_handshake(method, headers)
response = server_handshake_response(client_key)

# ...and the caller checks the answer.
version, status, reply_headers = parse_http_head(response)
print(status, reply_headers["sec-websocket-accept"] == compute_accept(key))
```

Output:

```
s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
101 True
```

- A bad call (the wrong method, no `Upgrade`, version 8, a key that is
  not 16 bytes) raises `HandshakeError` naming what was wrong.
- `parse_http_head` returns `(method, target, headers)` for a request
  and `(version, status_code, headers)` for a response. Header names
  come back lower-cased, and repeated headers are joined with `", "`.
  Header names and the `Upgrade`/`Connection` values are matched
  whatever their case.

### Talking

Once the line is open, every message travels in small envelopes called
frames. The [next page](websocket-frames.md) opens them up. A
`pynet.ws.WebSocket` hides the details:

- A long message may arrive in several pieces. You only ever see the
  finished message.
- A `PING` ("are you there?") is answered with a `PONG` for you.
- It checks the rules: text must be valid UTF-8 (the usual way of
  storing text as bytes), a message must fit in `max_message_size`
  (1 MiB by default), and frames from a client must be masked (see the
  next page). Break a rule and it hangs up with the matching close
  code.
- Sends go through a [lock](sync-primitives.md), so a pong can never
  be wedged into the middle of another frame's bytes.

### Hanging Up Politely

You do not just slam the phone down. Whoever wants to finish says
"goodbye" (a `CLOSE` frame with a code and a reason), the other side
says "goodbye" back, and only then is the line put down.

```
Client                                 Server
  |  CLOSE 1000 "bye"                    |
  | -----------------------------------> |  recv() raises WebSocketClosed(1000, "bye")
  |                      CLOSE 1000      |
  | <----------------------------------- |
  |  close() returns                     |
  X  TCP connection closed               X
```

- `close()` sends the goodbye, waits for the reply, then closes the
  stream, all within 5 seconds (`CLOSE_TIMEOUT`). Calling it twice is
  harmless.
- That one deadline covers sending the goodbye too. If another task is
  stuck pushing a big message to a peer that has stopped reading, our
  `CLOSE` would be stuck in the queue behind it. When time runs out we
  drop the line at once (`abort()`), which also frees the stuck sender,
  and the conversation ends with 1006.
- Pongs we owe the other side get the same deadline: a pong that cannot
  get out in time ends the conversation instead of freezing `recv()`.
- Once a conversation is over, every `recv()` and send raises the same
  `WebSocketClosed`. It is a kind of `ConnectionClosedError`, so code
  that catches that still works. `ws.closed` and `ws.close_code` tell
  you how it ended.

### Close Codes

| Code | Name | Meaning |
|------|------|---------|
| 1000 | `CLOSE_NORMAL` | All done, goodbye. |
| 1001 | `CLOSE_GOING_AWAY` | Leaving (page closed, server shutting down). |
| 1002 | `CLOSE_PROTOCOL_ERROR` | You broke the rules (unmasked client frame, stray continuation...). |
| 1003 | `CLOSE_UNSUPPORTED_DATA` | I cannot accept that kind of data. |
| 1005 | -- | The CLOSE had no code. Only ever reported, never sent. |
| 1006 | -- | The line dropped with no CLOSE at all. Only ever reported, never sent. |
| 1007 | `CLOSE_INVALID_UTF8` | Your text (or close reason) was not valid UTF-8. |
| 1009 | `CLOSE_TOO_BIG` | Your message was bigger than I can swallow. |
| 1011 | `CLOSE_INTERNAL_ERROR` | My handler crashed. |

### Answering and Dialling

- `serve_websocket(handler, host, port)` is a whole switchboard: it
  reads each request's head (at most 16 KiB), checks the handshake,
  answers `101`, and runs `handler(ws)`. A bad request gets
  `400 Bad Request` and is hung up on. When the handler returns, the
  connection is closed with 1000; if it crashes, with 1011.
- `accept_websocket(reader, writer, method=..., headers=...)` does only
  the answering part, for a web server (like PyWeb) that has already
  read the request head itself.
- `connect_websocket(host, port, path="/")` dials, then checks that the
  answer is `101` with the right `Sec-WebSocket-Accept`. It refuses any
  other answer, a wrong accept value, or a server that hangs up.

### From a Browser

Start the example server (`uv run python examples/ws_echo.py`), then
paste this into a web page (for example a file `echo.html` opened in
your browser). It is not run by our tests:

```html
<!-- paste into a browser page -->
<input id="msg" value="hello"> <button id="send">Send</button>
<pre id="log"></pre>
<script>
  const log = (line) => (document.getElementById("log").textContent += line + "\n");
  const ws = new WebSocket("ws://127.0.0.1:8765/");
  ws.onopen = () => log("connected");
  ws.onmessage = (event) => log("echo: " + event.data);
  ws.onclose = (event) => log("closed " + event.code);
  document.getElementById("send").onclick = () => ws.send(document.getElementById("msg").value);
</script>
```

The browser does the handshake and masking for you; our server does
the rest.

## Why Does This Matter?

A web page cannot open a plain TCP connection, but it can open a
WebSocket. That makes WebSockets the usual way to push live updates to
a browser: chat messages, game moves, a progress bar, a scoreboard.
Use `accept_websocket` to upgrade a connection that a web server (such
as PyWeb) has already accepted, and `connect_websocket` to dial a
WebSocket server from Python. For two Python programs you control,
plain [messaging](messaging.md) over TCP is simpler.

## What We Test

- The RFC 6455 example key gives the RFC's accept value.
- Header names and the `Upgrade`/`Connection` values work in any case.
- Wrong method, missing `Upgrade`, version 8 and a 15-byte key are
  rejected.
- The 101 response and upgrade request are byte-for-byte what we
  expect.
- Malformed HTTP heads raise `HandshakeError`.
- `b64_decode_bytes` returns binary data exactly and rejects bad
  Base64.
- Text and binary messages echo back; the example server echoes both.
- Closing with 1000 "bye" reaches the server exactly; codes are echoed.
- A peer that vanishes gives 1006; `close()` gives up after its
  timeout, even when a big send to a peer that never reads is stuck
  ahead of the goodbye; a pong stuck the same way ends `recv()` with
  1006.
- After closing, every call raises `WebSocketClosed`.
- Bad handshakes get `400 Bad Request`; the client rejects a non-101
  answer, a wrong accept value, and a server that hangs up.

## What's Next

Open up the envelopes that carry every message:
[WebSocket Frames](websocket-frames.md).

## See Also

- [PyWeb: WebSockets in PyWeb](https://robcox2910.github.io/pyweb/concepts/websockets-in-pyweb/)
  shows how a web server answers the phone call and upgrades the
  connection.
