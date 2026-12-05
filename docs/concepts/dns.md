---
title: "Build your own DNS lookup in Python: the internet's phone book"
description: "How DNS turns a name like example.com into an IP address, explained with a phone book and a small Python resolver."
---

# DNS

## The Phone Book

You know your friend's name is "Alice", but your phone needs her
number (555-0123) to make the call. The **phone book** maps names
to numbers.

**DNS** (Domain Name System) does the same for the internet. You
type a name like `example.com` and DNS translates it to an **IP
address** (Internet Protocol address) such as `203.0.113.7` -- the
number your computer needs to make the connection. (`203.0.113.7` is a
made-up example. Addresses starting `203.0.113.` are kept aside for
examples like this one, and a real site's address can change over
time.)

## How DNS Works (Simplified)

```
You type: example.com
    │
    └── Your computer asks the DNS server:
        "What's the IP for example.com?"
    │
    └── DNS server replies (example answer):
        "203.0.113.7"
    │
    └── Your computer connects to 203.0.113.7
```

In reality there's a chain of DNS servers: the root servers point to
the servers for the ending of the name (the top-level domain, or TLD,
like `.com`), and those point to the server that knows the actual
answer (the authoritative server). But the concept is the same: look up
a name, get a number.

## DNS in PyNet

```python
from pynet.dns import is_valid_ipv4, resolve

# "localhost" always means "this computer", so this works offline too.
print(resolve("localhost"))  # 127.0.0.1

# A real name needs an internet connection. The answer is a string of
# four numbers with dots, and it can change over time.
ip = resolve("example.com")
print(is_valid_ipv4(ip))  # True
```

Our educational DNS resolver uses Python's `socket.getaddrinfo` under
the hood, but wraps it in a simple interface that teaches the concept.
It asks for IPv4 addresses (the four-number kind) only. A name that
can't be found raises a `DNSError`.

## What We Test

- `localhost` resolves to `127.0.0.1`.
- Unknown hostnames raise a `DNSError`.
- `is_valid_ipv4` accepts real addresses and refuses broken ones: too
  many or too few parts, numbers over 255, leading zeros, and digits
  from other alphabets.

## What's Next

We have the address and the phone number. Time to make the call.
Head to [HTTP Client](http-client.md).
