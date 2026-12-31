---
title: "Build your own reliable network in Python, step by step"
description: "A hands-on tutorial: build registered mail for computers in about 100 lines of plain Python, with packets, checksums, a wobbly wire that loses things, receipts and resending."
---

# Build your own reliable network, step by step

In this tutorial you'll write a small network from nothing, in about 100
lines of plain Python. No libraries, nothing to install: just Python 3.10
or newer and a text editor.

On the [home page](index.md), TCP is registered mail. The post office
numbers every package, gets a signature when it's delivered, and sends it
again if it goes missing. You'll build the same thing for computers. Your
program will chop
a message into small numbered packets and send them along a wire that
sometimes loses one or scrambles it. The far end checks each packet,
throws away broken ones and sends back a receipt. The sender keeps trying
until every receipt has come back, so the whole message gets through
even though the wire is wobbly.

Nothing here touches a real network. The wire is a Python object that
follows a plan you give it, so the program prints exactly the same thing
every time you run it. PyNet, the full project these docs describe, is
the grown-up version.

Make a new file called `tiny_net.py` and build it up as you go.

## Step 1: Packets With a Checksum

Networks don't send a whole message in one go. They send small parcels
called packets. Each of yours has a kind (`"DATA"` for a piece of the
message, `"ACK"` for a receipt), a number, and the text it carries.

Wires aren't perfect, and now and then a bit gets flipped on the way.
So each packet also carries a checksum: a number worked out from
everything inside it. The receiver works the number out again. If the
two don't match, something changed on the way.

Your checksum adds up the number behind each character. TCP and UDP
use the same idea: each of them carries a 16-bit checksum made by adding
the packet up in 16-bit chunks.

```python
def checksum(text):
    """Add up the character codes in some text, keeping the total below 65536."""
    return sum(text.encode()) % 65536


class Packet:
    """One packet: what kind it is, its number, what it carries, and a checksum."""

    def __init__(self, kind, seq, data=""):
        self.kind = kind  # "DATA" for a piece of the message, "ACK" for a receipt
        self.seq = seq
        self.data = data
        self.checksum = checksum(f"{kind}{seq}{data}")

    def is_intact(self):
        """Work the checksum out again and see if it still matches."""
        return self.checksum == checksum(f"{self.kind}{self.seq}{self.data}")

    def __repr__(self):
        """Show the packet in a short, readable way, like DATA 0 'Hello'."""
        if self.data:
            return f"{self.kind} {self.seq} {self.data!r}"
        return f"{self.kind} {self.seq}"
```

The `__repr__` method decides what a packet looks like when you print it.

Try it:

```python
packet = Packet("DATA", 0, "Hello")
print(packet, packet.checksum, packet.is_intact())
packet.data = "Jello"
print(packet, packet.is_intact())
```

```text
DATA 0 'Hello' 830 True
DATA 0 'Jello' False
```

Changing one letter changed the total, so `is_intact` caught it. A plain
sum like this has blind spots, though: swap two letters round and the
total stays the same.

## Step 2: A Wobbly Wire

Next you need something to carry packets, and it has to go wrong
sometimes so you can see what happens. Real networks lose packets when
a router gets too busy, and cables can be noisy. Your wire follows a
plan instead: for each packet it either passes it on (`"ok"`), drops it
(`"lose"`) or messes up its first character (`"scramble"`). When the
plan runs out, everything gets through.

A scrambled packet keeps its old checksum, just like a real packet
damaged on the way. `copy` makes a copy for the wire to damage, so the
sender's own packet stays as it was. Put this line at the very top of
your file:

```python
from copy import copy
```

Then add the wire:

```python
class Wire:
    """A wobbly wire that loses or scrambles packets, following a fixed plan."""

    def __init__(self, name, plan=()):
        self.name = name
        self.plan = list(plan)  # "ok", "lose" or "scramble" for each packet, in turn

    def carry(self, packet):
        """Carry a packet along the wire, returning what comes out the other end."""
        what = self.plan.pop(0) if self.plan else "ok"
        if what == "lose":
            print(f"  {self.name}: {packet} was lost")
            return None
        if what == "scramble":
            packet = copy(packet)
            packet.data = "#" + packet.data[1:]
            print(f"  {self.name}: {packet} got scrambled")
        return packet
```

Try it:

```python
wire = Wire("wire", ["ok", "lose", "scramble"])
for word in ["one", "two", "three"]:
    print("came out:", wire.carry(Packet("DATA", 0, word)))
```

```text
came out: DATA 0 'one'
  wire: DATA 0 'two' was lost
came out: None
  wire: DATA 0 '#hree' got scrambled
came out: DATA 0 '#hree'
```

## Step 3: Sign for the Delivery

The receiver is the person at the door signing for the parcel. For
each packet that arrives it does three things:

1. Check the checksum. A broken packet is thrown away and gets no
   receipt at all.
2. Look at the number. If it's the one it was waiting for, keep the
   data and wait for the next number. If it's a number it has already
   got, the sender must have sent it twice, so ignore the copy.
3. Either way, send back an ACK with the same number. ACK is short for
   acknowledge, which means "I got it".

Without the numbers in point 2, a packet that arrived twice would end up
in the message twice. TCP numbers its data for the same reason.

```python
class Receiver:
    """The far end: checks each packet, keeps new ones, and sends back a receipt."""

    def __init__(self):
        self.expected = 0  # the number of the next new packet
        self.received = []

    def handle(self, packet):
        """Look at a packet that arrived and return the ACK to send back, or None."""
        if not packet.is_intact():
            print(f"  receiver: checksum wrong on {packet}, thrown away")
            return None
        if packet.seq == self.expected:
            self.received.append(packet.data)
            self.expected += 1
        else:
            print(f"  receiver: already have {packet.seq}, ignoring the copy")
        return Packet("ACK", packet.seq)
```

Try it:

```python
receiver = Receiver()
print(receiver.handle(Packet("DATA", 0, "Hello")))
print(receiver.handle(Packet("DATA", 0, "Hello")))
broken = Packet("DATA", 1, "world")
broken.data = "#orld"
print(receiver.handle(broken))
print(receiver.received)
```

```text
ACK 0
  receiver: already have 0, ignoring the copy
ACK 0
  receiver: checksum wrong on DATA 1 '#orld', thrown away
None
['Hello']
```

The copy still got an ACK, on purpose. Step 4 explains why.

## Step 4: Try Again Until You Get a Receipt

Now the sender. It sends a packet, then waits for the ACK with that
packet's number. If no ACK comes back, it sends the same packet again.
In a real network the sender sets a timer, and running out of time
counts as "no ACK". Here there's no clock, so a lost or broken packet in
either direction simply means no ACK this time round.

There are two ways the ACK can go missing. The data might never arrive,
or the data arrives but the ACK gets lost on the way back. The sender
can't tell which, so it sends again either way. In the second case the
receiver gets a copy of something it already has. That's why it ignores
the copy but still sends an ACK: otherwise the sender would keep trying
forever.

If the wire is cut, nothing will ever get through, so the sender gives
up after `MAX_TRIES` goes. Put these two constants near the top of
your file, just under the import:

```python
MAX_TRIES = 4
PACKET_SIZE = 5
```

Then add the sender:

```python
def send_all(pieces, wire_out, wire_back, receiver):
    """Send each piece in turn, waiting for its ACK and resending if none comes."""
    for seq, piece in enumerate(pieces):
        for attempt in range(1, MAX_TRIES + 1):
            packet = Packet("DATA", seq, piece)
            print(f"send {packet} (try {attempt})")
            arrived = wire_out.carry(packet)
            ack = receiver.handle(arrived) if arrived else None
            ack = wire_back.carry(ack) if ack else None
            if ack and ack.is_intact() and ack.seq == seq:
                print(f"  got ACK {seq}")
                break
        else:
            print(f"gave up on {seq} after {MAX_TRIES} tries")
            return False
    return True
```

The `else` on the inner `for` loop only runs if the loop finished
without a `break`, which here means no ACK came back on any try.

Try it, with a wire that loses the first packet and scrambles the
second:

```python
receiver = Receiver()
wire_out = Wire("wire out", ["lose", "scramble"])
print(send_all(["Hi"], wire_out, Wire("wire back"), receiver), receiver.received)
```

```text
send DATA 0 'Hi' (try 1)
  wire out: DATA 0 'Hi' was lost
send DATA 0 'Hi' (try 2)
  wire out: DATA 0 '#i' got scrambled
  receiver: checksum wrong on DATA 0 '#i', thrown away
send DATA 0 'Hi' (try 3)
  got ACK 0
True ['Hi']
```

## Step 5: Chop the Message Up

Real networks have a largest packet size. On Ethernet it's usually 1500
bytes, so a big file or web page goes as many packets. Your
`PACKET_SIZE` is just 5 characters so you can watch it happen. The last
function cuts the message into pieces, sends them all in order and
glues together what the receiver kept:

```python
def send_message(text, wire_out, wire_back):
    """Chop a message into small pieces, send them all, and return what arrived."""
    pieces = [text[i : i + PACKET_SIZE] for i in range(0, len(text), PACKET_SIZE)]
    receiver = Receiver()
    if send_all(pieces, wire_out, wire_back, receiver):
        return "".join(receiver.received)
    return None
```

Try it:

```python
print(send_message("Hello, Alice!", Wire("wire out"), Wire("wire back")))
```

```text
send DATA 0 'Hello' (try 1)
  got ACK 0
send DATA 1 ', Ali' (try 1)
  got ACK 1
send DATA 2 'ce!' (try 1)
  got ACK 2
Hello, Alice!
```

## The Whole Program

Here's everything together, with a demo at the bottom. Save it as
`tiny_net.py` and run `python tiny_net.py`:

<!-- tutorial:program:start -->
```python
from copy import copy

MAX_TRIES = 4
PACKET_SIZE = 5


def checksum(text):
    """Add up the character codes in some text, keeping the total below 65536."""
    return sum(text.encode()) % 65536


class Packet:
    """One packet: what kind it is, its number, what it carries, and a checksum."""

    def __init__(self, kind, seq, data=""):
        self.kind = kind  # "DATA" for a piece of the message, "ACK" for a receipt
        self.seq = seq
        self.data = data
        self.checksum = checksum(f"{kind}{seq}{data}")

    def is_intact(self):
        """Work the checksum out again and see if it still matches."""
        return self.checksum == checksum(f"{self.kind}{self.seq}{self.data}")

    def __repr__(self):
        """Show the packet in a short, readable way, like DATA 0 'Hello'."""
        if self.data:
            return f"{self.kind} {self.seq} {self.data!r}"
        return f"{self.kind} {self.seq}"


class Wire:
    """A wobbly wire that loses or scrambles packets, following a fixed plan."""

    def __init__(self, name, plan=()):
        self.name = name
        self.plan = list(plan)  # "ok", "lose" or "scramble" for each packet, in turn

    def carry(self, packet):
        """Carry a packet along the wire, returning what comes out the other end."""
        what = self.plan.pop(0) if self.plan else "ok"
        if what == "lose":
            print(f"  {self.name}: {packet} was lost")
            return None
        if what == "scramble":
            packet = copy(packet)
            packet.data = "#" + packet.data[1:]
            print(f"  {self.name}: {packet} got scrambled")
        return packet


class Receiver:
    """The far end: checks each packet, keeps new ones, and sends back a receipt."""

    def __init__(self):
        self.expected = 0  # the number of the next new packet
        self.received = []

    def handle(self, packet):
        """Look at a packet that arrived and return the ACK to send back, or None."""
        if not packet.is_intact():
            print(f"  receiver: checksum wrong on {packet}, thrown away")
            return None
        if packet.seq == self.expected:
            self.received.append(packet.data)
            self.expected += 1
        else:
            print(f"  receiver: already have {packet.seq}, ignoring the copy")
        return Packet("ACK", packet.seq)


def send_all(pieces, wire_out, wire_back, receiver):
    """Send each piece in turn, waiting for its ACK and resending if none comes."""
    for seq, piece in enumerate(pieces):
        for attempt in range(1, MAX_TRIES + 1):
            packet = Packet("DATA", seq, piece)
            print(f"send {packet} (try {attempt})")
            arrived = wire_out.carry(packet)
            ack = receiver.handle(arrived) if arrived else None
            ack = wire_back.carry(ack) if ack else None
            if ack and ack.is_intact() and ack.seq == seq:
                print(f"  got ACK {seq}")
                break
        else:
            print(f"gave up on {seq} after {MAX_TRIES} tries")
            return False
    return True


def send_message(text, wire_out, wire_back):
    """Chop a message into small pieces, send them all, and return what arrived."""
    pieces = [text[i : i + PACKET_SIZE] for i in range(0, len(text), PACKET_SIZE)]
    receiver = Receiver()
    if send_all(pieces, wire_out, wire_back, receiver):
        return "".join(receiver.received)
    return None


if __name__ == "__main__":
    wire_out = Wire("wire out", ["ok", "lose", "ok", "scramble", "ok"])
    wire_back = Wire("wire back", ["ok", "ok", "lose", "ok", "ok", "ok"])
    print("arrived:", send_message("Hello, Alice!", wire_out, wire_back))
    print()
    cut = Wire("cut wire", ["lose"] * MAX_TRIES)
    print("arrived:", send_message("Hi", cut, Wire("wire back")))
```
<!-- tutorial:program:end -->

<!-- tutorial:output:start -->
```text
send DATA 0 'Hello' (try 1)
  got ACK 0
send DATA 1 ', Ali' (try 1)
  wire out: DATA 1 ', Ali' was lost
send DATA 1 ', Ali' (try 2)
  got ACK 1
send DATA 2 'ce!' (try 1)
  wire out: DATA 2 '#e!' got scrambled
  receiver: checksum wrong on DATA 2 '#e!', thrown away
send DATA 2 'ce!' (try 2)
  wire back: ACK 2 was lost
send DATA 2 'ce!' (try 3)
  receiver: already have 2, ignoring the copy
  got ACK 2
arrived: Hello, Alice!

send DATA 0 'Hi' (try 1)
  cut wire: DATA 0 'Hi' was lost
send DATA 0 'Hi' (try 2)
  cut wire: DATA 0 'Hi' was lost
send DATA 0 'Hi' (try 3)
  cut wire: DATA 0 'Hi' was lost
send DATA 0 'Hi' (try 4)
  cut wire: DATA 0 'Hi' was lost
gave up on 0 after 4 tries
arrived: None
```
<!-- tutorial:output:end -->

Each piece of Alice's message got through in the end. Piece 1 was lost,
so it went again. Piece 2 arrived scrambled and was thrown away, then
its ACK was lost on the way back, so the receiver saw it a second time
and ignored the copy. The message still came out right, with nothing
missing and nothing doubled. The cut wire is different: after four tries
the sender stopped and said so.

## Make It Better

Your network works, but it's slow. It sends one packet and then sits
waiting for the ACK, so the wire is idle most of the time. Real TCP keeps
lots of packets on the way at once and works out its waiting time from
how long ACKs take to come back. Here are some ideas, with the PyNet
pages that go further:

- Say hello before you start. TCP opens every connection with a
  three-way handshake (SYN, SYN-ACK, ACK). See [TCP](concepts/tcp.md).
- Try the opposite approach: send and don't wait for anything. See
  [UDP](concepts/udp.md) for when that's the better choice.
- Measure how long a packet takes to get there and back, the way `ping`
  does. See [Ping (ICMP)](concepts/ping.md).
- Wait longer after each failed try instead of trying again straight
  away. See [heartbeats and reconnect](concepts/heartbeats-and-reconnect.md),
  where a client redials with backoff and jitter.
- Use real timeouts. See [timers](concepts/timers.md) for how an event
  loop keeps track of lots of them.
- TCP hands the other end one long stream of bytes, so it needs a way to
  tell where one message stops. See [framing](concepts/framing.md).
- Send over real sockets. See [streams](concepts/streams.md).

Or install PyNet and compare it with yours: `pip install fromscratch-pynet`.

<!-- series:next-tutorial:start -->
## What's Next

Want to go deeper? The [PyNet docs](index.md) explain every idea from this tutorial in more detail and show what the full project can do.

Next tutorial: [PyWeb](https://robcox2910.github.io/pyweb/tutorial/): you'll build a tiny web server that reads your browser's requests and sends back the right page, or a 404.

Or pick any other tutorial from the [Build It Yourself](https://robcox2910.github.io/tutorials/) page. Each one stands on its own, so you can start wherever you like.
<!-- series:next-tutorial:end -->
