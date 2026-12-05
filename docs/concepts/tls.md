---
title: "Build your own TLS handshake simulation in Python: the secret handshake"
description: "How TLS agrees on a cipher suite before encrypting a connection, explained with a secret handshake and simulated in Python."
---

# TLS Handshake

## The Secret Handshake

Imagine you and your friend have a secret handshake that proves
you're really who you say you are. Once you've done the handshake,
you switch to a secret language that only you two understand.

**TLS** (Transport Layer Security) does this for the internet. It's
the "S" in HTTPS. Before any data is sent, the client and server
perform a **handshake** to:

1. **Verify identity** -- "Are you really google.com?"
2. **Agree on encryption** -- "Let's use AES-256"
3. **Exchange keys** -- "Here's my half of the secret"

Here is a simplified TLS 1.3 handshake:

```
Client                          Server
  │── ClientHello ────────────►│   "I speak TLS 1.3, I know AES/ChaCha,
  │                             │    and here's my half of the secret"
  │◄── ServerHello ────────────│   "Let's use AES-256, here's my half"
  │◄── Certificate ────────────│   "Here's my ID card (certificate)"
  │◄── Finished ───────────────│   "Ready! Everything from now is encrypted"
  │── Finished ───────────────►│   "Agreed!"
  │                             │
  │══ Encrypted data ══════════│   🔒 All data is now encrypted
```

In TLS 1.3 each side's half of the shared secret travels inside its
hello message, so the handshake takes only one round trip. From the
certificate onwards, the messages are already encrypted.

## The Key Ideas

| Step | What Happens | Analogy |
|------|-------------|---------|
| ClientHello | Client lists what it supports | "I speak English and French" |
| ServerHello | Server picks the best option | "Let's speak French" |
| Certificate | Server proves its identity | Showing your passport |
| Key shares (inside the hellos) | Both sides create a shared secret | Mixing two paint colours |
| Finished | Both confirm they agree | The secret handshake |

## TLS Handshake in PyNet

```python
from pynet.tls import ClientHello, ServerHello, TLSVersion

hello = ClientHello(
    version=TLSVersion.TLS_1_3,
    cipher_suites=["AES_256_GCM", "CHACHA20_POLY1305"],
)

response = ServerHello(
    version=TLSVersion.TLS_1_3,
    chosen_cipher="AES_256_GCM",
)

# Or use negotiate() to pick the best shared cipher automatically:
from pynet.tls import negotiate

server_ciphers = ["AES_256_GCM", "AES_128_GCM"]
result = negotiate(hello, server_ciphers)
print(result.chosen_cipher)  # AES_256_GCM
```

A **cipher suite** is a named recipe for encrypting the connection.
`negotiate` walks down the client's list in order and picks the first
one the server also knows, so the client's favourite wins. If they
share none, it raises a `ValueError`. This is a simulation of the
choosing step only: nothing is actually encrypted.

## What We Test

- ClientHello keeps its version and list of ciphers.
- `negotiate` picks the first cipher in the client's list that the
  server supports, and answers with the client's version.
- No shared cipher raises a `ValueError`.

## What's Next

That's the end of the first path. You've met TCP, UDP, WebSocket, SMTP,
FTP, Ping, Base64 and TLS: the ideas behind much of what happens when
you use the internet.

Ready to make it real? The second path builds a working event loop and
real network connections, starting with [The Event Loop](event-loop.md).
