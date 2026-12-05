---
title: "Build your own JSON client in Python: structured letters"
description: "How programs talk to web APIs with JSON: sending a Python dict as JSON and reading JSON replies back."
---

# JSON Client

## Structured Conversations

When you talk to a friend, you use sentences. When your program talks
to a web API, it uses **JSON** -- a structured format that both sides
understand:

```json
{"name": "Alice", "score": 95, "active": true}
```

JSON (JavaScript Object Notation) looks a lot like a Python dictionary.
A **JSON client** sends JSON data and reads JSON replies. Many mobile
apps, weather apps and other web services talk to their servers this
way. A web service that programs talk to like this is called an
**API** (Application Programming Interface).

## JSON Client in PyNet

`api.example.com` below is a pretend address, so this shows the shape
of the calls rather than something you can run as it is. Swap in a real
`http://` JSON API to try it.

```python
from pynet.json_client import json_get, json_post

# GET a JSON API: the reply comes back as a Python dict.
data = json_get("http://api.example.com/users/1")
# for example: {'name': 'Alice', 'age': 25}

# POST JSON data: PyNet turns the dict into JSON text for you.
result = json_post("http://api.example.com/users", {
    "name": "Bob",
    "age": 30
})
# for example: {'id': 2, 'status': 'created'}
```

## What We Test

- JSON replies, including empty and nested ones, become dicts.
- A reply that isn't JSON, or is JSON but not an object (`{...}`),
  raises an `HTTPError`.

## What's Next

You've followed a web request from the address, through DNS, to HTTP
and JSON. Underneath HTTP is TCP, which makes sure every byte arrives.
Head to [TCP](tcp.md) to see how.
