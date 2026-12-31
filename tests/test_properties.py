"""Property-based tests -- rules that must hold for *every* input.

An ordinary test checks one example someone thought of: "frame the word
``hi``, and the bytes are ``00 00 00 02 h i``". A property test states a
rule instead, such as "however the network chops up the bytes, the
receiver gets back exactly the messages that were sent", and lets
Hypothesis invent hundreds of messages, and hundreds of ways to chop them,
to try to break it. If one breaks the rule, Hypothesis *shrinks* it down to
the smallest input that still fails, and shows you that.

Each test below says its rule in plain English in its docstring. The
strategies at the top are recipes for making random inputs; each one is
named for what it makes.

The HTTP format properties (request and response heads written out and
read back, Content-Length by the plain rules, junk refused only with
``HttpParseError``) grew out of PyWeb's, along with ``pynet.http1``.

No test here opens a socket, starts a thread or sleeps: bytes travel
through a ``PretendPipe`` (``tests/pretend_pipe.py``) that hands them over
in exactly the chunks the test chose.

The step-by-step check of a whole conversation against a plain list lives
in ``tests/test_model.py``. See ``docs/property-testing.md`` for the
walk-through.
"""

import base64
import binascii
import contextlib
import io
import ipaddress
import re
import socket
from http.client import HTTPResponse
from typing import cast
from urllib.parse import quote, urlencode

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pynet.base64 import b64_decode_bytes, b64_encode
from pynet.dns import is_valid_ipv4
from pynet.errors import (
    ConnectionClosedError,
    FrameTooLargeError,
    HandshakeError,
    HTTPError,
    HttpParseError,
    ProtocolError,
)
from pynet.framing import MAX_FRAME_SIZE, PEER_CLOSED_MESSAGE, encode_frame
from pynet.http import _parse_response
from pynet.http1 import (
    KNOWN_METHODS,
    SUPPORTED_VERSIONS,
    RequestHead,
    ResponseHead,
    encode_chunk,
    encode_response_head,
    parse_request_head,
    parse_response_head,
    request_body_length,
    response_body_framing,
    split_target,
    wants_keep_alive,
)
from pynet.messaging import Message, MessageDecoder, encode_message
from pynet.streams import read_response
from pynet.url import parse_url
from pynet.ws import (
    MAX_CONTROL_PAYLOAD,
    Frame,
    FrameReader,
    Opcode,
    encode_ws_frame,
    parse_http_head,
)
from tests.pretend_pipe import FrameInbox, PretendPipe, pretend_reader, read_until_hang_up, run_now
from tests.strategies import PROPERTY_TIMEOUT, chunks_of, header_names, messages

# A WebSocket payload over 125 bytes needs a longer length field, so test
# payloads go a little past that; 64 KiB ones (the longest field) would
# make every example slow and add nothing a short one doesn't show.
MOST_WS_PAYLOAD_BYTES = 300
# Junk frame readers accept at most this many payload bytes, so a random
# header claiming more is refused (FrameTooLargeError) instead of waited for.
JUNK_PAYLOAD_LIMIT = 64
WS_LIMIT = 1 << 20
# An over-long octet has this many digits: past int()'s 4,300-digit limit.
OVER_LONG_DIGITS = 5000

# --- HTTP format constants ---------------------------------------------------
# A head with a handful of headers finds the same bugs as one with a hundred,
# and the limit (``DEFAULT_MAX_HEADERS``) is 100, so stay well under it.
MOST_HEADERS = 8

# The smallest and largest status any response may carry. ``http.client``
# quietly skips over ``100 Continue`` replies (it's waiting for the real one),
# so the standard-library round-trip starts at 200.
FIRST_STATUS = 100
FIRST_FINAL_STATUS = 200
LAST_STATUS = 599

# The only statuses a bad request head may be refused with: 400 (bad
# request), 411 (length required), 431 (headers too big), 501 (unknown
# method), 505 (bad version). A bad response is always 502 (bad gateway).
REFUSALS = frozenset({400, 411, 431, 501, 505})
BAD_REQUEST = 400
BAD_GATEWAY = 502

# Statuses with a body, for the read_response chunking property.
STATUSES_WITH_A_BODY = [200, 201, 404, 500]

# A Content-Length is 1 to 18 plain digits, the most pynet.http1 reads.
PLAIN_DIGITS = re.compile(r"[0-9]{1,18}")

# Bytes that look blank but aren't a space or a tab: vertical tab, form
# feed, \x1c, "next line" (\x85) and the no-break space (\xa0).
BLANK_LOOKALIKES = "\x0b\x0c\x1c\x85\xa0"

# A damaged head gets at most this many random edits.
MOST_EDITS = 4

# Header lines that have tripped up web servers before: a folded line, two
# framings at once, numbers too long or that disagree. Random bytes would
# hardly ever spell one, so they're spliced into good heads on purpose.
NASTY_LINES = [
    " folded onto the line above",
    "\tfolded with a tab",
    "Transfer-Encoding: chunked",
    "Content-Length: " + "9" * 19,
    "Content-Length: 5, 6",
    "Content-Length: -1",
    "Connection: close, keep-alive",
]

# The headers that decide how a body is framed; the chunking property adds
# its own, so random extra headers must not use these names.
FRAMING_NAMES = frozenset({"content-length", "transfer-encoding"})

pytestmark = PROPERTY_TIMEOUT  # see tests/strategies.py

# --- Strategies: recipes for random inputs -----------------------------------
# messages() and chunks_of() live in tests/strategies.py, shared with the
# model check.


def payloads() -> st.SearchStrategy[list[bytes]]:
    """Make a list of message payloads: any bytes, empty ones included."""
    return st.lists(st.binary())


BASE64_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


@st.composite
def base64_groups(draw: st.DrawFn) -> str:
    """Make a group of four: Base64 letters, then 0 to 3 "=" signs (3 is never right)."""
    padding = draw(st.sampled_from(["", "=", "==", "==="]))
    letters = draw(
        st.text(alphabet=BASE64_LETTERS, min_size=4 - len(padding), max_size=4 - len(padding))
    )
    return letters + padding


def base64ish_text() -> st.SearchStrategy[str]:
    """Make text that is often Base64 and often nearly Base64: odd padding, stray marks."""
    groups = st.lists(base64_groups()).map("".join)
    with_stray_marks = st.text(alphabet=BASE64_LETTERS + "=-_ \né")
    return groups | with_stray_marks


@st.composite
def websocket_frames(draw: st.DrawFn) -> Frame:
    """Make any legal WebSocket frame: control frames are final and at most 125 bytes."""
    # The control-frame rule is RFC 6455 section 5.5; encode_ws_frame refuses the rest.
    opcode = draw(st.sampled_from(Opcode))
    if opcode >= Opcode.CLOSE:
        return Frame(True, opcode, draw(st.binary(max_size=MAX_CONTROL_PAYLOAD)))
    return Frame(draw(st.booleans()), opcode, draw(st.binary(max_size=MOST_WS_PAYLOAD_BYTES)))


def mask_keys() -> st.SearchStrategy[bytes | None]:
    """Make a 4-byte mask key (a client talking) or None (a server talking)."""
    return st.none() | st.binary(min_size=4, max_size=4)


def bricks_joined(bricks: list[bytes]) -> st.SearchStrategy[bytes]:
    """Glue random picks from ``bricks`` (and a few random bytes) into one byte string."""
    return st.lists(st.sampled_from(bricks) | st.binary(max_size=3)).map(b"".join)


def number_ish_bytes() -> st.SearchStrategy[bytes]:
    """Make bytes that are often a number (decimal or hex), and often nearly one."""
    bricks = [b"0", b"5", b"f", b"-", b"+", b"_", b"x", b";", b" ", b"\r\n", b"hello"]
    return bricks_joined(bricks)


def status_lines() -> st.SearchStrategy[bytes]:
    """Make a status line whose code is a number, nearly a number, or missing."""
    with_code = number_ish_bytes().map(b"HTTP/1.1 %b OK\r\n".__mod__)
    return with_code | st.just(b"HTTP/1.1\r\n")


def http_headers() -> st.SearchStrategy[bytes]:
    """Make one header line that changes how the body is read, with an odd value or not."""
    content_length = number_ish_bytes().map(b"Content-Length: %b\r\n".__mod__)
    return st.just(b"Transfer-Encoding: chunked\r\n") | content_length


def http_responses() -> st.SearchStrategy[bytes]:
    """Make junk shaped like an HTTP response: a status line, a header or two, a blank line, a body."""
    return st.tuples(
        status_lines(),
        st.lists(http_headers(), max_size=2).map(b"".join),
        st.sampled_from([b"\r\n", b""]),
        number_ish_bytes(),
    ).map(b"".join)


def http_heads() -> st.SearchStrategy[bytes]:
    """Make junk that often looks like an HTTP head: start lines, header lines, colons."""
    return bricks_joined([b"GET / HTTP/1.1", b"HTTP/1.1 101 OK", b"\r\n", b" ", b":", b"Host"])


def message_frames() -> st.SearchStrategy[list[bytes]]:
    """Make frame payloads that are often nearly messages: J and B frames holding junk."""
    envelope_ish = bricks_joined(
        [
            b"J",
            b"B",
            b"{",
            b"}",
            b'"v":1',
            b'"type":"push"',
            b'"method":"m"',
            b'"attachments":1',
            b",",
        ]
    )
    return st.lists(st.binary() | envelope_ish)


def url_text() -> st.SearchStrategy[str]:
    """Make text that often looks like a URL: schemes, hosts, ports, paths, queries."""
    bricks = [
        "http",
        "://",
        "example.com",
        ":",
        "80",
        "x",
        "/",
        "?",
        "a=1",
        "&",
        "#",
        "=",
        "\u0663",
    ]
    return st.lists(st.sampled_from(bricks) | st.text(max_size=2)).map("".join)


def octet_ish_text() -> st.SearchStrategy[str]:
    """Make one piece of an IPv4 address: often a good number, sometimes an odd one."""
    good = ["0", "1", "25", "255"]
    # "\u0661" is an Arabic-Indic one, "\u00b2" a superscript two.
    # The last one is far longer than any octet: past 4,300 digits, int() itself refuses.
    odd = ["256", "01", "1000", "", "a", " 1", "+1", "\u0661", "\u00b2", "1" * OVER_LONG_DIGITS]
    return st.sampled_from(good) | st.sampled_from(odd)


def ipv4ish_text() -> st.SearchStrategy[str]:
    """Make text that often looks like an IPv4 address: pieces joined with dots, often four."""
    four_pieces = st.lists(octet_ish_text(), min_size=4, max_size=4)
    any_pieces = st.lists(octet_ish_text(), min_size=1, max_size=6)
    return (four_pieces | any_pieces).map(".".join)


# --- HTTP format strategies --------------------------------------------------
# header_names() lives in tests/strategies.py.


def methods() -> st.SearchStrategy[str]:
    """Pick one of the methods pynet.http1 knows: GET, POST, HEAD and friends."""
    return st.sampled_from(sorted(KNOWN_METHODS))


def versions() -> st.SearchStrategy[str]:
    """Pick one of the HTTP versions pynet.http1 speaks: ``HTTP/1.0`` or ``HTTP/1.1``."""
    return st.sampled_from(sorted(SUPPORTED_VERSIONS))


def targets() -> st.SearchStrategy[str]:
    """Make any request target: one word of any bytes, with no space, CR, LF or NUL."""
    # The request line is three words split by single spaces, so a target
    # can't hold a space; CR, LF and NUL are refused anywhere in a head.
    # The head is read as latin-1, so every character is one byte (1-255).
    letters = st.characters(min_codepoint=1, max_codepoint=0xFF, exclude_characters=" \r\n")
    return st.text(alphabet=letters, min_size=1)


def trim_spaces(text: str) -> str:
    """Remove spaces and tabs from both ends, as HTTP does around a header value."""
    return text.strip(" \t")


def header_values() -> st.SearchStrategy[str]:
    """Make any header value a message may carry: any bytes but CR, LF and NUL."""
    # RFC 9110 section 5.5: spaces and tabs around a value are padding, not
    # part of it, so the value itself never starts or ends with one. Other
    # blank-looking bytes (form feed, \x85, a no-break space) *are* part of
    # it. Random text hardly ever starts or ends with one, so sometimes one
    # is stuck on each end on purpose.
    letters = st.characters(min_codepoint=1, max_codepoint=0xFF, exclude_characters="\r\n")
    ends = st.sampled_from(["", *BLANK_LOOKALIKES])
    return st.tuples(ends, st.text(alphabet=letters), ends).map("".join).map(trim_spaces)


def any_headers() -> st.SearchStrategy[list[tuple[str, str]]]:
    """Make a short list of headers with any legal names and values, repeats and all."""
    return st.lists(st.tuples(header_names(), header_values()), max_size=MOST_HEADERS)


def request_heads() -> st.SearchStrategy[RequestHead]:
    """Make any request head pynet.http1 accepts: method, target, version and a few headers."""
    return st.builds(RequestHead, methods(), targets(), versions(), any_headers())


def write_head(head: RequestHead) -> bytes:
    """Write a request head out the way a browser would, without the final blank line."""
    lines = [f"{head.method} {head.target} {head.version}"]
    lines += [f"{name}: {value}" for name, value in head.headers]
    return "\r\n".join(lines).encode("latin-1")


def damage(draw: st.DrawFn, raw: bytes) -> bytes:
    """Cut, swap or splice in a few random bytes at random places in ``raw``."""
    damaged = bytearray(raw)
    for _ in range(draw(st.integers(min_value=1, max_value=MOST_EDITS))):
        start = draw(st.integers(min_value=0, max_value=len(damaged)))
        cut = draw(st.integers(min_value=0, max_value=3))
        damaged[start : start + cut] = draw(st.binary(max_size=3))
    return bytes(damaged)


def splice_nasty_line(draw: st.DrawFn, raw: bytes) -> bytes:
    """Slip one well-known troublemaker line in after the first line of ``raw``."""
    lines = raw.split(b"\r\n")
    where = draw(st.integers(min_value=1, max_value=len(lines)))
    lines.insert(where, draw(st.sampled_from(NASTY_LINES)).encode("latin-1"))
    return b"\r\n".join(lines)


@st.composite
def damaged_heads(draw: st.DrawFn) -> bytes:
    """Make a good request head, then cut, swap or splice in a few random bytes."""
    return damage(draw, write_head(draw(request_heads())))


@st.composite
def heads_with_a_nasty_line(draw: st.DrawFn) -> bytes:
    """Make a good request head with one well-known troublemaker line slipped in."""
    return splice_nasty_line(draw, write_head(draw(request_heads())))


def any_heads() -> st.SearchStrategy[bytes]:
    """Make any bytes at all that might arrive as a request head, junk or nearly right."""
    # Pure random bytes almost never get past the first word, so most of the
    # time start from a good head and damage it, or slip a nasty line in.
    return st.one_of(st.binary(), damaged_heads(), heads_with_a_nasty_line())


def content_lengths() -> st.SearchStrategy[str]:
    """Make a Content-Length value: digits, maybe padded, maybe a comma list like ``5, 5``."""
    # Spaces and tabs are allowed padding; the blank lookalikes are not.
    # "²" is a digit to Python's isdigit() but not to HTTP.
    padding = st.sampled_from(["", " ", "\t", *BLANK_LOOKALIKES])
    digits = st.text(alphabet="0123456789\u00b2", min_size=1, max_size=20)
    one_number = st.tuples(padding, digits, padding).map("".join)
    return st.lists(one_number, min_size=1, max_size=3).map(",".join)


def reason_phrases() -> st.SearchStrategy[str]:
    """Make a status line's reason: visible ASCII words, like ``Not Found``."""
    # RFC 9110 section 15: the reason is human-readable text. Stick to
    # visible ASCII, single spaces inside, so http.client reads it as-is.
    word = st.text(alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E), min_size=1)
    return st.lists(word, max_size=3).map(" ".join)


def response_header_values() -> st.SearchStrategy[str]:
    """Make a response header value: visible ASCII, with single spaces inside."""
    # http.client splits lines on more than CR and LF (form feed, \x85 and
    # others), so the standard-library round-trip sticks to RFC 9110's plain
    # "visible characters and spaces" (section 5.5) to compare like with like.
    return reason_phrases()


def response_headers() -> st.SearchStrategy[list[tuple[str, str]]]:
    """Make a short list of plain response headers, repeats and all."""
    pair = st.tuples(header_names(), response_header_values())
    return st.lists(pair, max_size=MOST_HEADERS)


def statuses() -> st.SearchStrategy[int]:
    """Make any status a response may carry: 100 to 599."""
    return st.integers(min_value=FIRST_STATUS, max_value=LAST_STATUS)


@st.composite
def written_response_heads(draw: st.DrawFn) -> bytes:
    """Write out a good response head, without the final blank line."""
    raw = encode_response_head(draw(statuses()), draw(reason_phrases()), draw(any_headers()))
    return raw[: -len(b"\r\n\r\n")]


@st.composite
def damaged_response_heads(draw: st.DrawFn) -> bytes:
    """Make a good response head, then damage it or slip in a troublemaker line."""
    raw = draw(written_response_heads())
    if draw(st.booleans()):
        return damage(draw, raw)
    return splice_nasty_line(draw, raw)


def plain_texts() -> st.SearchStrategy[str]:
    """Make any text that can be written as UTF-8: emoji, accents, ``?``, ``%``, ``+``..."""
    # Lone surrogates (category Cs) can't be written in UTF-8 at all, so no
    # URL could ever carry one.
    return st.text(alphabet=st.characters(exclude_categories=("Cs",)))


@st.composite
def replies(draw: st.DrawFn) -> bytes:
    """Write a whole response: a head, then a Content-Length body or a chunked one."""
    extra = draw(
        st.lists(
            st.tuples(
                header_names().filter(lambda name: name.lower() not in FRAMING_NAMES),
                header_values(),
            ),
            max_size=MOST_HEADERS,
        )
    )
    status = draw(st.sampled_from(STATUSES_WITH_A_BODY))
    pieces = draw(st.lists(st.binary(min_size=1)))
    body = b"".join(pieces)
    if draw(st.booleans()):
        head = encode_response_head(status, "", [*extra, ("Content-Length", str(len(body)))])
        return head + body
    head = encode_response_head(status, "", [*extra, ("Transfer-Encoding", "chunked")])
    return head + b"".join(encode_chunk(piece) for piece in pieces) + encode_chunk(b"")


# --- HTTP format helpers -----------------------------------------------------


class FakeSocket:
    """Just enough of a socket for ``http.client`` to read bytes we already have."""

    def __init__(self, data: bytes) -> None:
        """Remember the bytes the 'server' sent."""
        self._data = data

    def makefile(self, mode: str) -> io.BytesIO:
        """Hand the bytes over as a file, which is all ``http.client`` needs."""
        assert mode == "rb"
        return io.BytesIO(self._data)


def length_the_slow_way(values: list[str]) -> tuple[str, int]:
    """Work out what Content-Length values mean by the plain rules of HTTP.

    Split on commas, trim spaces and tabs (and nothing else), and every piece
    must be 1 to 18 plain digits, all the same number. Otherwise: 400.
    """
    pieces = [piece.strip(" \t") for value in values for piece in value.split(",")]
    if not all(PLAIN_DIGITS.fullmatch(piece) for piece in pieces):
        return ("refused", BAD_REQUEST)
    numbers = {int(piece) for piece in pieces}
    return ("length", numbers.pop()) if len(numbers) == 1 else ("refused", BAD_REQUEST)


def length_or_refusal(head: RequestHead) -> tuple[str, int]:
    """Ask pynet.http1 for the body length: ``("length", n)``, or ``("refused", status)``."""
    try:
        return ("length", request_body_length(head))
    except HttpParseError as refusal:
        return ("refused", refusal.status)


def read_or_refuse(raw: bytes) -> int | None:
    """Read a request head the way a server does; return the refusal's status, or None.

    It catches only ``HttpParseError``. Any other exception escapes and fails
    the test, which is the point: a server only knows how to answer that one.
    """
    try:
        head = parse_request_head(raw)
        request_body_length(head)
        split_target(head.target)
        wants_keep_alive(head)
    except HttpParseError as refusal:
        return refusal.status
    return None


def read_response_head_or_refuse(raw: bytes, method: str) -> int | None:
    """Read a response head the way a client does; return the refusal's status, or None.

    Like ``read_or_refuse``, it catches only ``HttpParseError``.
    """
    try:
        response_body_framing(parse_response_head(raw), request_method=method)
    except HttpParseError as refusal:
        return refusal.status
    return None


def read_reply(pieces: list[bytes]) -> tuple[ResponseHead, bytes]:
    """Hand ``pieces`` over through a pretend pipe and read one response from it."""
    pipe = PretendPipe()
    for piece in pieces:
        pipe.hand_over(piece)
    return run_now(read_response(pretend_reader(pipe)))


# --- Helpers -----------------------------------------------------------------


def stdlib_decode(text: str) -> bytes | None:
    """Decode ``text`` with Python's own ``base64``; None means it refused."""
    try:
        return base64.b64decode(text, validate=True)
    except binascii.Error, ValueError:  # ValueError: text that isn't ASCII
        return None


def our_decode(text: str) -> bytes | None:
    """Decode ``text`` with ``b64_decode_bytes``; None means it raised ValueError."""
    try:
        return b64_decode_bytes(text)
    except ValueError:
        return None


def ipaddress_says_valid(text: str) -> bool:
    """Return whether Python's own ``ipaddress`` accepts ``text`` as an IPv4 address."""
    try:
        ipaddress.IPv4Address(text)
    except ValueError:
        return False
    return True


# --- Base64: same answers as the standard library ----------------------------


@given(data=st.binary())
def test_base64_encode_matches_the_standard_library(data: bytes) -> None:
    """Encoding any bytes gives exactly the text Python's own base64 gives."""
    assert b64_encode(data) == base64.b64encode(data).decode("ascii")


@given(text=base64ish_text())
def test_base64_decode_matches_the_standard_library(text: str) -> None:
    """Any text decodes to the bytes Python's base64 gives, and is refused exactly when it refuses."""
    assert our_decode(text) == stdlib_decode(text)


@given(data=st.binary())
def test_base64_round_trip(data: bytes) -> None:
    """Decoding what we encoded gives back the very same bytes."""
    assert b64_decode_bytes(b64_encode(data)) == data


# --- Round trips across random chunk splits ----------------------------------


@given(sent=payloads(), data=st.data())
def test_frames_survive_any_chunking(sent: list[bytes], data: st.DataObject) -> None:
    """However the bytes are cut up, the receiver gets exactly the frames sent, then a clean close."""
    wire = b"".join(encode_frame(payload) for payload in sent)
    inbox = FrameInbox(max_frame_size=MAX_FRAME_SIZE)
    for chunk in data.draw(chunks_of(wire)):
        inbox.pipe.hand_over(chunk)

    received, goodbye = read_until_hang_up(inbox)

    assert received == sent
    assert goodbye == PEER_CLOSED_MESSAGE


@given(sent=st.lists(websocket_frames()), mask_key=mask_keys(), data=st.data())
def test_websocket_frames_survive_any_chunking(
    sent: list[Frame], mask_key: bytes | None, data: st.DataObject
) -> None:
    """However the bytes are cut up, a FrameReader gets exactly the frames sent, unmasked."""
    wire = b"".join(encode_ws_frame(frame, mask_key=mask_key) for frame in sent)
    pipe = PretendPipe()
    for chunk in data.draw(chunks_of(wire)):
        pipe.hand_over(chunk)
    pipe.hang_up()
    reader = FrameReader(pretend_reader(pipe), expect_masked=mask_key is not None)

    received = [run_now(reader.read(WS_LIMIT)) for _ in sent]

    assert repr(received) == repr(sent)
    with pytest.raises(ConnectionClosedError):  # and nothing extra after them
        run_now(reader.read(WS_LIMIT))


@given(sent=st.lists(messages()))
def test_messages_survive_the_codec(sent: list[Message]) -> None:
    """Feeding every frame encode_message makes to one decoder gives back the same messages."""
    decoder = MessageDecoder()
    received = [
        message
        for msg in sent
        for frame in encode_message(msg)
        if (message := decoder.feed(frame)) is not None
    ]

    assert repr(received) == repr(sent)


# --- Parsers on junk: only the errors they promise ---------------------------
# Each test feeds a parser junk and lets through only the error its
# docstring promises: ``contextlib.suppress(HTTPError)`` means "an
# HTTPError is fine, stop here quietly". There is no assert after it.
# Anything else -- an IndexError, a ValueError, a hang stopped by the
# 10-second timeout -- escapes and fails the test.


@given(raw=st.binary() | http_responses())
def test_http_parser_only_raises_http_error(raw: bytes) -> None:
    """Any bytes at all parse into a Response or raise HTTPError, never anything else."""
    with contextlib.suppress(HTTPError):
        _parse_response(raw)


@given(raw=st.binary() | http_heads())
def test_handshake_parser_only_raises_handshake_error(raw: bytes) -> None:
    """Any bytes at all parse into an HTTP head or raise HandshakeError, never anything else."""
    with contextlib.suppress(HandshakeError):
        parse_http_head(raw)


@given(raw=st.binary(), expect_masked=st.booleans())
def test_websocket_reader_only_raises_its_errors(raw: bytes, expect_masked: bool) -> None:
    """Reading frames from any bytes ends in ProtocolError, FrameTooLargeError or ConnectionClosedError."""
    pipe = PretendPipe()
    if raw:
        pipe.hand_over(raw)
    pipe.hang_up()
    reader = FrameReader(pretend_reader(pipe), expect_masked=expect_masked)
    with contextlib.suppress(ProtocolError, FrameTooLargeError, ConnectionClosedError):
        while True:
            run_now(reader.read(JUNK_PAYLOAD_LIMIT))


@given(frames=message_frames())
def test_message_decoder_only_raises_protocol_error(frames: list[bytes]) -> None:
    """Feeding any frames to a MessageDecoder gives messages, None or ProtocolError, never anything else."""
    decoder = MessageDecoder()
    for frame in frames:
        with contextlib.suppress(ProtocolError):
            decoder.feed(frame)


@given(raw=st.text() | url_text())
def test_url_parser_only_raises_value_error(raw: str) -> None:
    """Any text at all parses into a URL or raises ValueError, never anything else."""
    with contextlib.suppress(ValueError):
        parse_url(raw)


@given(text=st.text() | ipv4ish_text())
def test_ipv4_check_agrees_with_ipaddress(text: str) -> None:
    """is_valid_ipv4 says True exactly when Python's own ipaddress accepts the text."""
    assert is_valid_ipv4(text) == ipaddress_says_valid(text)


# --- The HTTP format: heads written out read back the same -------------------


@given(head=request_heads())
def test_request_head_written_out_reads_back_the_same(head: RequestHead) -> None:
    """Whatever request head you write out, reading it back gives the very same head."""
    parsed = parse_request_head(write_head(head))
    assert parsed == head
    # Headers stay a list of pairs: repeats are kept, in the order they came,
    # and each name keeps its own capital letters. ``repr`` checks that too.
    assert repr(parsed) == repr(head)


@given(status=statuses(), reason=reason_phrases(), headers=any_headers())
def test_response_head_written_out_reads_back_the_same(
    status: int, reason: str, headers: list[tuple[str, str]]
) -> None:
    """Whatever response head you write out, reading it back gives the very same head."""
    raw = encode_response_head(status, reason, headers)
    parsed = parse_response_head(raw[: -len(b"\r\n\r\n")])
    assert parsed == ResponseHead("HTTP/1.1", status, reason, headers)


@given(raw=any_heads())
def test_any_bytes_give_a_head_or_http_parse_error(raw: bytes) -> None:
    """Whatever bytes arrive, a server reads a request head or gets HttpParseError, nothing else."""
    status = read_or_refuse(raw)
    # A refusal is sent back as the answer, so it must be one the docs list.
    assert status is None or status in REFUSALS


@given(raw=st.binary() | damaged_response_heads(), method=methods())
def test_any_bytes_give_a_response_head_or_http_parse_error(raw: bytes, method: str) -> None:
    """Whatever bytes arrive, a client reads a response head or gets a 502 HttpParseError."""
    status = read_response_head_or_refuse(raw, method)
    assert status in {None, BAD_GATEWAY}


@given(values=st.lists(content_lengths(), min_size=1, max_size=2))
def test_content_length_follows_the_plain_rules(values: list[str]) -> None:
    """Content-Length is read exactly as the plain rules of HTTP say, or refused."""
    head = RequestHead("POST", "/", "HTTP/1.1", [("Content-Length", v) for v in values])
    assert length_or_refusal(head) == length_the_slow_way(values)


@given(
    status=st.integers(min_value=FIRST_FINAL_STATUS, max_value=LAST_STATUS),
    reason=reason_phrases(),
    headers=response_headers(),
)
def test_response_head_reads_back_with_the_standard_library(
    status: int, reason: str, headers: list[tuple[str, str]]
) -> None:
    """Python's own http.client reads back every status, reason and header we write."""
    raw = encode_response_head(status, reason, headers)
    reply = HTTPResponse(cast("socket.socket", FakeSocket(raw)))
    reply.begin()
    assert (reply.status, reply.reason) == (status, reason)
    assert reply.getheaders() == headers


@given(path=plain_texts(), query=st.lists(st.tuples(plain_texts(), plain_texts())))
def test_quoted_target_splits_back_into_path_and_query(
    path: str, query: list[tuple[str, str]]
) -> None:
    """A path and query escaped by Python's urllib split back into exactly what went in."""
    target = quote("/" + path) + "?" + urlencode(query)
    assert split_target(target) == ("/" + path, query)


@given(reply=replies(), data=st.data())
def test_read_response_survives_any_chunking(reply: bytes, data: st.DataObject) -> None:
    """However the bytes of a reply are cut up, read_response reads the very same reply."""
    assert read_reply(data.draw(chunks_of(reply))) == read_reply([reply])
