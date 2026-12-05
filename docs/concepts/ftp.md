---
title: "Build your own FTP session in Python: sending packages"
description: "How FTP moves files with a control channel and a data channel: logging in, listing and fetching files, simulated in Python."
---

# FTP

## Sending Packages vs Letters

HTTP is great for web pages (letters). But what about big files
(packages)? You wouldn't mail a sofa in a letter envelope!

**FTP** (File Transfer Protocol) is designed for moving files. It
uses two separate connections:

1. **Control channel** -- for commands (like talking to the clerk)
2. **Data channel** -- for the actual file transfer (the delivery truck)

```
Client                      Server
  │── USER alice ──────────►│   "Who are you?"
  │◄── 331 Password? ──────│
  │── PASS secret ─────────►│   "OK, logged in"
  │◄── 230 Login OK ────────│
  │── LIST ────────────────►│   "What files do you have?"
  │◄── (file listing) ──────│   (sent on data channel)
  │── RETR file.txt ────────►│   "Send me this file"
  │◄── (file data) ─────────│   (sent on data channel)
  │── QUIT ─────────────────►│   "Goodbye!"
```

## FTP in PyNet

```python
from pynet.ftp import FTPCommand, build_ftp_session

commands = [
    FTPCommand("USER", "alice"),
    FTPCommand("PASS", "secret"),
    FTPCommand("LIST"),
    FTPCommand("RETR", "readme.txt"),
    FTPCommand("QUIT"),
]

session = build_ftp_session(commands)
print(session)
```

Output:

```
USER alice
PASS secret
LIST
RETR readme.txt
QUIT
```

This is a simulation: PyNet writes out the control-channel commands
but doesn't connect to an FTP server or open a data channel. Each
command line ends with `\r\n` (a carriage return and a new line), the
line ending most network protocols use. The numbers in the picture
above, like `331` and `230`, are the server's reply codes.

## What We Test

- FTP commands format correctly, with or without an argument.
- Sessions keep the commands in order, separated by `\r\n`.

## What's Next

How do you know if a server is even there? Head to [Ping](ping.md).
