---
title: "Build your own HTTP/1.1 parser in Python: strict heads and bodies"
description: "How to read and write HTTP/1.1 messages safely: heads, Content-Length, chunked bodies, and why strict parsing stops request smuggling."
---

# HTTP Messages

## Sorting the Post

Picture the sorting room at a post office. Bags of letters arrive all day.
Before anything is delivered, someone checks each envelope: is the address
label written properly? Are the stickers on the envelope ones we know how
to read? Anything smudged, folded oddly or labelled twice with different
addresses goes straight into the "refused" tray.

`pynet.http1` is that sorting room for HTTP/1.1. Bytes come in; it reads
the **head** of each message (the first line plus the headers), decides
how long the **body** is, and refuses anything that looks suspicious. It
never touches a socket or an event loop: it is pure "bytes in, values out",
so it is easy to test and the same code serves every part of PyNet:

- PyNet's [HTTP client](http-client.md) reads replies with it.
- PyNet's [WebSocket handshake](websocket-real.md) reads and writes its
  upgrade heads with it.
- `pynet.streams.read_response` reads one reply off a stream with it.

## Heads: Requests and Responses

A request head is a request line and some headers:

```
GET /hello?name=Ada HTTP/1.1
Host: example.com
```

A response head is a status line and some headers:

```
HTTP/1.1 404 Not Found
Content-Length: 0
```

Each line ends with CR LF (`\r\n`), and a blank line (`\r\n\r\n` in all)
ends the head. Both parsers take the head *without* that blank line.

```python
import os

from pynet.http1 import HttpParseError, parse_request_head, parse_response_head
from pynet.loop import run
from pynet.streams import pipe_reader, read_response

# A request head, without its blank line.
head = parse_request_head(b"GET /hello?name=Ada HTTP/1.1\r\nHost: example.com")
print(head.method, head.target, head.headers)  # GET /hello?name=Ada [('Host', 'example.com')]

# A response head.
reply = parse_response_head(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0")
print(reply.status, reply.reason)  # 404 Not Found

# A bare LF is refused, with the status a server would answer.
try:
    parse_request_head(b"GET / HTTP/1.1\nHost: example.com")
except HttpParseError as error:
    print(error.status, error)  # 400 bare CR, LF or NUL in the head


async def main() -> None:
    """Read one chunked reply from a pipe, leaving the next bytes unread."""
    read_fd, write_fd = os.pipe()
    os.write(
        write_fd,
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
        b"5\r\nhello\r\n7\r\n, world\r\n0\r\n\r\nNEXT",
    )
    os.close(write_fd)
    reader = pipe_reader(read_fd)
    head, body = await read_response(reader)
    print(head.status, body)  # 200 b'hello, world'
    print(await reader.read())  # b'NEXT'


run(main())
```

`HttpParseError` is a kind of `HTTPError` and carries a `.status`: the
answer a server should send. A bad *request* gets 400, 411, 431, 501 or
505. A bad *response* always gets 502 (Bad Gateway), because the other
end broke the rules, not you.

## The Rules

There is one idea behind every rule: **when two programs could disagree,
pick the stricter reading**. The rules are the same for requests and
responses:

| Rule | What is refused |
|---|---|
| Line endings | Lines end in CR LF only. A bare CR, a bare LF or a NUL byte anywhere is refused. |
| Folded lines | A header line that starts with a space or tab ("obs-fold", an old way to continue the line above) is refused. |
| Header names | Only "token" characters: letters, digits and a few symbols such as `-`, `_`, `.` and `!` (RFC 9110 lists them). No spaces, so `Bad Name: x` is refused. |
| Padding | Only spaces and tabs around a value are trimmed. A vertical tab or a no-break space is part of the value. |
| Content-Length | 1 to 18 plain ASCII digits (`²` and `+3` are not digits here). A comma list like `5, 5` is fine; repeats must agree. |
| CL + TE | `Content-Length` together with `Transfer-Encoding` is refused. |
| Status | Exactly three plain digits, from 100 to 599. The reason may be left out (`HTTP/1.1 204`). |
| Writing | `encode_request_head` and `encode_response_head` refuse CR, LF and NUL anywhere, so nobody can split one message into two on the way out. They also refuse header names that aren't tokens (`"Content-Length "` would write `Content-Length : 5`, which a lax reader might still obey), and `encode_request_head` refuses a target with a space, tab or other control character and any version but `HTTP/1.0` or `HTTP/1.1`. |

## How Long Is the Body?

A request (`request_body_length`) has a body only if it says
`Content-Length`. A request with `Transfer-Encoding` alone gets 411
(Length Required): servers built on this format only accept a declared
length.

A response is more varied, so `response_body_framing` answers with one of
three shapes:

- `Length(n)`: exactly `n` bytes follow. A reply to `HEAD`, any 1xx, a 204
  and a 304 are always `Length(0)`, whatever their headers say: they never
  carry a body.
- `Chunked()`: the body comes in parcels, each labelled with its size in
  hexadecimal, ending with a parcel of size `0`. Extensions after a `;`
  and trailer headers after the last parcel are allowed and skipped, but
  a bare CR, LF or NUL inside them is refused, just as in a head: a
  reader that ends a line at a lone LF would otherwise see a different
  end of the message.
  Only a single `chunked` encoding is accepted; anything else (such as
  `gzip, chunked`) is refused.
- `UntilClose()`: neither header is there, so the body runs until the
  server hangs up.

A 1xx other than 101 is an **interim** reply: `100 Continue` ("go on,
send the body") or `103 Early Hints` ("start fetching these while I
think"). The real reply follows it on the same connection. `is_interim`
spots one, and both the client and `read_response` skip them (up to
`MAX_INTERIM_REPLIES`) and hand you the real reply. A `101 Switching
Protocols` is final: after it the connection speaks another protocol,
such as WebSocket.

`decode_chunked` unwraps a whole chunked body you already have.
`pynet.streams.read_response` does the same job on a live stream: it
reads the head, then exactly the body, and stops. It never reads past the
end of the reply, so a connection the server keeps open is ready for the
next one. It also checks sizes *before* reading, so a chunk that claims
to be `ffffffffffffffffff` bytes long is refused instead of waited for.

## Why Bare LF and CL + TE Are Dangerous

Imagine two sorting rooms in a row: a front desk (a proxy or a cache)
and the real post office behind it (the server). Each one reads the same
bag of bytes and decides where one letter ends and the next begins.

If they **disagree**, an attacker can hide a second letter inside the
first. The front desk thinks it passed on one harmless request. The
server sees two, and the second one was never checked by the front desk.
That trick is called **request smuggling**.

Every rule above closes one way to disagree:

- **A bare LF.** One program treats `\n` as the end of a line and another
  waits for `\r\n`. Now they disagree about which bytes are headers and
  which are body.
- **Content-Length and Transfer-Encoding together.** One program trusts
  the length, the other unwraps the chunks. The bytes left over become
  the smuggled request.
- **Two Content-Length values that disagree.** One program takes the first,
  another the last.
- **Blank lookalikes.** `Content-Length: 0` followed by a vertical tab
  looks like `0` to Python's `.strip()`, but not to a stricter server.

From the parser's side the answer is always the same: if a message could
be read two ways, it is refused. A parser that refuses a little too much
costs a confused client an error page; a parser that accepts too much
can let an attacker past the front desk.

## What We Test

- `tests/test_http1.py` has a refusal table for request and response
  heads, Content-Length, framing, chunked bodies and both encoders.
- `tests/test_streams.py` checks `read_response` on Content-Length,
  chunked (with extensions and trailers), HEAD and 204 replies, bodies
  that run until close, limits and cut-off replies.
- `tests/test_properties.py` checks that heads written out read back the
  same, that any bytes give a head or an `HttpParseError`, and that
  `read_response` reads the same reply however the bytes are cut (see
  [Property Testing](../property-testing.md)).

## What's Next

A WebSocket starts life as one HTTP request and one HTTP reply. Now that
we can read both, make the phone call go real:
[WebSocket, For Real](websocket-real.md).

## See Also

- [HTTP Client](http-client.md) -- the strict client built on this format.
- [PyWeb: Keep-Alive](https://robcox2910.github.io/pyweb/concepts/keep-alive/) -- how a server reuses one connection for many requests.
- [PyWeb: Limits and Timeouts](https://robcox2910.github.io/pyweb/concepts/limits-and-timeouts/) -- the server's policy: how long to wait, how big is too big, which status to answer.
