# HTTP Client

## Writing and Mailing Letters

A web server receives letters and sends replies. A **client** is the
other side: it writes the letter and waits for a reply.

An HTTP client:
1. **Builds a request** (the letter) -- method, URL, headers, body
2. **Sends it** to the server (mails the letter)
3. **Reads the response** (opens the reply)

## Making Requests with PyNet

```python
from pynet.http import get, post

# GET request (ask for a page)
response = get("http://example.com")
response.status   # 200
response.body     # "<html>..."

# POST request (send data)
response = post("http://httpbin.org/post", body='{"name": "Alice"}')
response.status   # 200
```

## Request vs Response (From the Client's View)

| | Request (you send) | Response (you receive) |
|---|---|---|
| **First line** | `GET /about HTTP/1.1` | `HTTP/1.1 200 OK` |
| **Headers** | `Host: example.com` | `Content-Type: text/html` |
| **Body** | (optional, for POST) | The page content |

## How Long Is the Letter?

The reader needs to know where the body ends. Servers tell you in one of two
ways:

- **`Content-Length: 12`** -- "the body is exactly 12 bytes". Notice it's
  *bytes*, not letters: an emoji like 🙂 is one letter but four bytes. That's
  why PyNet reads the response as raw bytes and only turns it into text at the
  very end.
- **`Transfer-Encoding: chunked`** -- the server doesn't know the size up
  front, so it sends the body in numbered parcels. Each parcel starts with its
  size (in hexadecimal), and an empty parcel of size `0` means "that's
  everything":

  ```
  5\r\nhello\r\n        <- a 5-byte parcel
  7\r\n, world\r\n      <- a 7-byte parcel
  0\r\n\r\n             <- the end
  ```

  PyNet unwraps the parcels and gives you `hello, world`.

If a reply is cut off -- fewer bytes than promised, or no final empty parcel --
or the status line is nonsense, you get a clear `HTTPError` rather than half a
page.

## Strict by Design

The client doesn't read replies itself. It hands them to
[`pynet.http1`](http-messages.md), PyNet's shared HTTP/1.1 sorting room,
and writes its requests with the same module. That module is strict on
purpose, so the client **refuses**:

- replies whose lines end in a bare LF instead of CR LF,
- two `Content-Length` values that disagree,
- `Content-Length` together with `Transfer-Encoding`,
- header names with spaces (or other odd characters) in them,
- a status that isn't three digits from 100 to 599.

Each of those is a way for two programs to disagree about where a message
ends, which is how request smuggling works (see
[HTTP Messages](http-messages.md#why-bare-lf-and-cl-te-are-dangerous)).
Every refusal is an `HttpParseError`, a kind of `HTTPError` with
`.status == 502`, so `except HTTPError` still catches it.

The same goes for what you send: a header value with a line break in it
(`{"X": "a\r\nEvil: 1"}`) raises `ValueError` before anything leaves your
computer, because it would split your request into two. So does a header
name that isn't a token (`"Content-Length "`), and a header value with a
character latin-1 can't write, such as an emoji (that one is a
`UnicodeEncodeError`, which is a kind of `ValueError`).

The path is different: it is part of the address, so the client writes
anything that isn't plain ASCII as UTF-8 percent escapes.
`get("http://example.com/café")` sends `GET /caf%C3%A9 HTTP/1.1`, which is
exactly how a server reads it back.

A few real servers still send bare LFs. This teaching client chooses to
refuse them rather than guess.

### In Async Code

`get` and `post` block. In code that runs on PyNet's event loop, open a
connection with `pynet.streams.open_connection`, write a head made by
`pynet.http1.encode_request_head`, and read the reply with
`pynet.streams.read_response`. It reads the head and exactly the body
(Content-Length, chunked, or until the server hangs up), never reads
past the end of the reply, and refuses heads and bodies over its limits.

## What We Test

- GET requests return a response with status and body.
- POST requests send a body to the server.
- Headers are included in the request.
- Connection errors raise clear exceptions.
- A tiny real server on a free port answers `get()` and `post()` over TCP.
- Chunked bodies are reassembled; `Content-Length` counts bytes; cut-off
  replies and bad status lines raise `HTTPError`.
- LF-only replies, conflicting lengths, CL + TE and bad header names are
  refused, and a header that would split the request raises `ValueError`
  before a socket opens.

## Next Up

Many modern APIs speak JSON. Head to [JSON Client](json-client.md)
to learn how to talk to web APIs.

## See also

- [HTTP Messages](http-messages.md) -- the strict format the client reads and writes with.

- [PyWeb: requests](https://robcox2910.github.io/pyweb/concepts/requests/) -- the server that reads the letters this client sends.
