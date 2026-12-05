---
title: "Build your own SMTP session in Python: writing a postcard"
description: "How computers send email with SMTP: the HELO, MAIL FROM, RCPT TO and DATA conversation, simulated in Python."
---

# SMTP

## Writing a Postcard

When you send a postcard:
1. Write the sender and recipient addresses
2. Write the message
3. Drop it in a mailbox
4. The postal system delivers it

**SMTP** (Simple Mail Transfer Protocol) is how computers send email.
It's literally a conversation between your computer and a mail server:

```
You:    HELO mycomputer
Server: 250 Hello mycomputer

You:    MAIL FROM:<alice@example.com>
Server: 250 OK

You:    RCPT TO:<bob@example.com>
Server: 250 OK

You:    DATA
Server: 354 Start mail input

You:    Subject: Hello!
        Hi Bob, how are you?
        .
Server: 250 OK, message queued
```

## SMTP in PyNet

```python
from pynet.smtp import build_email, format_smtp_session

email = build_email(
    sender="alice@example.com",
    recipient="bob@example.com",
    subject="Hello!",
    body="Hi Bob, how are you?"
)

# See our side of the SMTP conversation
session = format_smtp_session(email)
print(session)
```

Output:

```
HELO localhost
MAIL FROM:<alice@example.com>
RCPT TO:<bob@example.com>
DATA
Subject: Hello!

Hi Bob, how are you?
.
QUIT
```

This is a simulation: PyNet writes out the commands your computer
would send, but doesn't connect to a mail server. The blank line
separates the email's headers (like `Subject:`) from its body, and
`QUIT` ends the conversation.

## What We Test

- Emails have sender, recipient, subject, and body.
- The SMTP session starts with `HELO`, has `MAIL FROM`, `RCPT TO`,
  the subject and the body, and ends with `QUIT`.

## What's Next

SMTP sends emails. FTP sends files. Head to [FTP](ftp.md).
