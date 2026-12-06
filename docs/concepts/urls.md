---
title: "Build your own URL parser in Python: the address on the envelope"
description: "How a web address is put together (scheme, host, port, path, query and fragment) and how to take one apart in Python."
---

# URLs

## The Address on the Envelope

Before you mail a letter, you write the address:

```
Ms. Alice Smith         ← who (host)
Apartment 443           ← door number (port)
123 Main Street         ← street (path)
London, UK              ← city/country (protocol tells us HOW to get there)
```

A **URL** (Uniform Resource Locator) is the address for something on
the internet:

```
https://example.com:443/about?page=2#section1
  │         │        │    │      │       │
  │         │        │    │      │       └── fragment (bookmark on the page)
  │         │        │    │      └── query (extra info)
  │         │        │    └── path (which page)
  │         │        └── port (which door)
  │         └── host (which building)
  └── scheme (how to get there: http, https, ftp)
```

In words: in `https://example.com:443/about?page=2#section1`, the scheme is
`https`, the host is `example.com`, the port is `443`, the path is `/about`, the
query is `page=2` and the fragment is `section1`.

## URLs in PyNet

```python
from pynet.url import parse_url

url = parse_url("https://example.com:8080/api/users?page=2")
print(url.scheme)  # https
print(url.host)    # example.com
print(url.port)    # 8080
print(url.path)    # /api/users
print(url.query)   # {'page': '2'}
```

A **port** is a numbered door on a computer. One computer can run many
services at once, and each one listens at its own door.

## Default Ports

If no port is specified, the scheme tells us:

| Scheme | Default Port |
|--------|-------------|
| `http` | 80 |
| `https` | 443 |
| `ftp` | 21 |

If there's no scheme at all, PyNet assumes `http`.

## What We Test

- All URL parts are parsed correctly.
- Default ports are assigned by scheme.
- Query parameters are parsed into a dictionary.
- Missing parts get sensible defaults.

## What's Next

We have the address. Now we need to look up the actual phone number.
Head to [DNS](dns.md).
