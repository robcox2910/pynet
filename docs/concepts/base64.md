---
title: "Build your own Base64 encoder in Python: photos in an email"
description: "How Base64 turns any bytes into safe text characters, why email and the web use it, and how to encode and decode in Python."
---

# Base64

## Encoding Photos for Email

Email was designed for text, not binary data like images. If you try
to send raw image bytes through email, they'll get corrupted.

**Base64** solves this by encoding binary data as text characters.
It takes every 3 bytes of binary and converts them to 4 text
characters from a safe alphabet (A-Z, a-z, 0-9, +, /).

```
Binary: [72, 101, 108]  →  "SGVs"
         H    e    l

"Hello" → "SGVsbG8="
```

The `=` at the end is padding (when the input isn't a multiple of 3).

## Why Base64 Matters

- **Email attachments** -- images and files are Base64-encoded
- **Data URLs** -- `<img src="data:image/png;base64,iVBOR...">`
- **API tokens** -- JWTs (JSON Web Tokens) carry JSON encoded with
  Base64url, a close cousin that swaps `+` and `/` for `-` and `_`
- **HTTP Basic Auth** -- `Authorization: Basic dXNlcjpwYXNz`

## Base64 in PyNet

`b64_encode` takes raw **bytes** (like the contents of a photo) or a
text string, and returns a safe Base64 string:

```python
from pynet.base64 import b64_decode, b64_decode_bytes, b64_encode

# Encode real binary bytes -- e.g. the first bytes of a PNG file.
print(b64_encode(bytes([0x89, 0x50, 0x4E])))  # iVBO

# Encode text (converted to UTF-8 bytes for you).
encoded = b64_encode("Hello, world!")
print(encoded)  # SGVsbG8sIHdvcmxkIQ==

# Decode back to text.
print(b64_decode(encoded))  # Hello, world!

# Decode back to raw bytes, for things that aren't text, like a photo.
print(b64_decode_bytes("iVBO"))  # b'\x89PN'
```

`b64_decode` gives you a **text** string, and `b64_decode_bytes` gives
you the raw **bytes**. UTF-8 is the usual way of turning text into
bytes.

## What We Test

- Encoding then decoding text returns the original, and
  `b64_decode_bytes` gives back every possible byte value unchanged.
- Broken Base64 input raises an error.
- Raw bytes (such as a PNG header) encode to the expected Base64.
- Known test vectors produce the expected output.
- Padding is added correctly for different input lengths.
- Empty input produces empty output.

## What's Next

We can encode data for safe transmission. But how do we make the
transmission itself secure? Head to [TLS](tls.md).
