"""Trusted computer only. No listener, credentials on disk or TV-side imports."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
import ipaddress
import json
import os
import re
import secrets
import ssl
import stat

import aiohttp


MOODS = ("Make me laugh", "Unwind", "Keep me guessing", "Take me away")


@dataclass(frozen=True)
class Preview:
    origin: str
    paired_browsers: tuple[str, ...]
    cards: tuple[tuple[str, str], ...]
    notice: str = ("Anyone near the TV and all paired browsers can see these suggestions. "
                   "They take focus for up to 30 seconds. Copies may persist.")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def plain(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable() and value.strip() == value


def suggestions(reply):
    if not isinstance(reply, str) or len(reply) > 8192:
        raise ValueError("Expected bounded text")
    try:
        row = json.loads(reply, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("Expected a single JSON row") from None
    if not isinstance(row, dict) or set(row) != {"cards"}:
        raise ValueError("Unexpected response")
    cards = row["cards"]
    if not isinstance(cards, list) or not 1 <= len(cards) <= 4:
        raise ValueError("Expected one to four films")
    result = []
    for card in cards:
        if (not isinstance(card, dict) or set(card) != {"title", "reason"}
                or not plain(card["title"], 120) or not plain(card["reason"], 200)):
            raise ValueError("Invalid film suggestion")
        result.append((card["title"], card["reason"]))
    return tuple(result)


async def ask(mood, preference, turn):
    """turn is the private owner's dedicated Actuarius transport, not a TV credential."""
    if mood not in MOODS or (preference != "" and not plain(preference, 240)):
        raise ValueError("Choose a mood and a short viewing preference")
    request_id = "films-" + secrets.token_hex(16)
    message = (
        'Recommend up to four real films for a shared TV. Return only JSON: '
        '{"cards":[{"title":"Film title","reason":"One short sentence"}]}. '
        'No Markdown, personal details, URLs, spoilers or availability claims. '
        'Title at most 120 characters, reason at most 200. Mood: ' + mood +
        '. Viewing preference: ' + preference
    )
    async with asyncio.timeout(100):
        event, result = await turn({"request_id": request_id, "message": message})
    if (event != "settled" or not isinstance(result, dict) or result.get("state") != "succeeded"
            or result.get("request_id") != request_id or result.get("message") != message
            or result.get("replies") != [{"bot_id": "a", "name": "Actuarius", "text": result.get("reply")}]):
        raise ValueError("No matching completed Actuarius turn")
    return suggestions(result["reply"])


def check_target(origin, tls):
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin)
            or not isinstance(tls, ssl.SSLContext) or not tls.check_hostname
            or tls.verify_mode != ssl.CERT_REQUIRED):
        raise ValueError("A verified, preconfigured Visus origin is required")


def browser_labels(labels):
    if (not isinstance(labels, list) or len(labels) > 32
            or not all(isinstance(s, str) and re.fullmatch(r"[A-F0-9]{4}(?:-[A-F0-9]{4}){2}", s)
                       for s in labels)
            or labels != sorted(set(labels))):
        raise ValueError("Invalid or ambiguous TV audience")
    return tuple(labels)


async def recommend(mood, preference, *, turn, origin, tls, invitation, review):
    """One attempt. The authenticated owner reviews privately, never on the TV."""
    check_target(origin, tls)
    cards = await ask(mood, preference, turn)
    # The broker owns grant acquisition and scoped cleanup. The model never
    # sees the target, the invitation, the paired browser IDs or the decision.
    loop = asyncio.get_running_loop()
    started = loop.time()
    async with invitation() as grant:
        seconds = grant["expiresIn"]
        if grant["origin"] != origin or type(seconds) is not int or not 1 <= seconds <= 90:
            raise ValueError("Unexpected TV invitation")
        preview = Preview(origin, browser_labels(grant["audience"]), cards)
        deadline = started + seconds
        if loop.time() >= deadline:
            return "refused"
        async with asyncio.timeout_at(min(deadline, loop.time() + 75)):
            if await review(preview) is not True:
                return "declined"
        return await _post_cards(origin, tls, grant, cards, lambda: loop.time() < deadline)


async def _post_cards(origin, tls, grant, cards, can_dispatch):
    payload = {"cards": [{"title": title, "reason": reason} for title, reason in cards]}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as client:
            if not can_dispatch():
                return "refused"
            async with client.post(origin + "/api/v1/assistant/picks", ssl=tls, json=payload,
                                   headers={"Authorization": "Bearer " + grant["token"]},
                                   allow_redirects=False) as response:
                if response.status == 204:
                    return "accepted"
                if response.status in (400, 401, 409):
                    return "refused"
    except (aiohttp.ClientError, TimeoutError):
        # The TV may already have accepted the row. Never resend.
        pass
    return "unknown"


def private_address(host):
    address = ipaddress.IPv4Address(host)
    networks = ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12", "100.64.0.0/10")
    if str(address) != "127.0.0.1" and not any(address in ipaddress.ip_network(net) for net in networks):
        raise ValueError("Expected a private Visus address")


def link_headers(link, origin):
    # Never use the supplied ticket to choose the destination or TLS trust.
    private_address(origin.removeprefix("https://").split(":")[0])
    if (not isinstance(link, dict) or set(link) != {"link", "origin", "expiresIn"}
            or link["origin"] != origin or type(link["expiresIn"]) is not int or link["expiresIn"] != 90
            or not isinstance(link["link"], str) or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", link["link"])):
        raise ValueError("Invalid Visus link or destination")
    return {"Authorization": "Bearer " + link["link"]}


def tv_trust(origin, certificate):
    """Use only the independently configured TV certificate or dedicated root."""
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cafile=certificate)
    tls.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    check_target(origin, tls)
    return tls


async def private_link(pipe, origin, certificate):
    """Consume one owner-supplied link; never derive trust from the pipe."""
    tls = tv_trust(origin, certificate)
    return await read_ticket(pipe, origin), tls


async def read_ticket(pipe, origin):
    if not stat.S_ISFIFO(os.fstat(pipe.fileno()).st_mode):
        raise ValueError("A private pipe is required")
    reader = asyncio.StreamReader(limit=1024)
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), pipe)
    try:
        async with asyncio.timeout(90):
            line = await reader.readline()
            if len(line) > 1024 or not line.endswith(b"\n") or await reader.read(1):
                raise ValueError("Expected one Visus link")
    finally:
        transport.close()
    try:
        link = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
        link_headers(link, origin)
    except (ValueError, RecursionError):
        raise ValueError("Invalid Visus link") from None
    return link


async def refuse_redirect(*_):
    # aiohttp ws_connect follows HTTP redirects unless stopped by a trace.
    raise ValueError("Visus redirects are not allowed")


async def listen_once(socket=None, *, link=None, authorize, turn, origin, tls, review, connected=None):
    """Use a private WSS link or a same-machine Unix fixture, never both.

    The private host must authorize the actual mood before any provider turn.
    TV selection alone is not consent: it could come from a paired remote.
    """
    async def request(index, invitation, dispatch):
        mood = MOODS[index]
        async with asyncio.timeout(25):
            preference = await authorize(mood)
        if preference is None:
            return "declined"

        async def decide(preview):
            return await review(preview) is True and dispatch()

        return await recommend(mood, preference, turn=turn, origin=origin, tls=tls,
                               invitation=invitation, review=decide)

    return await _broker(socket, link, origin, tls, request, connected=connected)


async def _broker(socket, link, origin, tls, request, *, connected=None):
    check_target(origin, tls)
    if (socket is None) == (link is None):
        raise ValueError("Select exactly one broker transport")
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(refuse_redirect)
    if socket is None:
        url = "wss://" + origin.removeprefix("https://") + "/api/v1/assistant/link"
        options = {"headers": link_headers(link, origin), "ssl": tls}
        connector = None
    else:
        url = "http://localhost/api/v1/assistant/films"
        options = {}
        connector = aiohttp.UnixConnector(path=str(socket))
    async with aiohttp.ClientSession(connector=connector, trace_configs=[trace]) as client:
        try:
            async with asyncio.timeout(5):
                ws = await client.ws_connect(url, max_msg_size=16384, heartbeat=10, **options)
        except (aiohttp.ClientError, TimeoutError):
            # A handshake exception may retain Authorization in request_info.
            raise ConnectionError("Visus connection failed; check trust and obtain a fresh link") from None
        async with ws:
            if connected is not None:
                connected()
            first = await ws.receive()
            if first.type != aiohttp.WSMsgType.TEXT:
                return "withdrawn"
            selection = first.json(loads=lambda text: json.loads(text, object_pairs_hook=unique))
            if not isinstance(selection, dict) or set(selection) != {"mood"}:
                raise ValueError("Invalid TV selection")
            index = selection["mood"]
            if type(index) is not int or index not in range(len(MOODS)):
                raise ValueError("Invalid TV mood")
            grant = asyncio.get_running_loop().create_future()
            sending = False

            @asynccontextmanager
            async def invitation():
                await ws.send_str("invite")
                yield await grant

            async def watch():
                # Read throughout review so Back, broker expiry or disconnect
                # closes the private dialog instead of leaving a stale decision.
                async for message in ws:
                    if grant.done() or message.type != aiohttp.WSMsgType.TEXT:
                        break
                    grant.set_result(message.json(loads=lambda text: json.loads(text, object_pairs_hook=unique)))

            def dispatch():
                nonlocal sending
                sending = not ws.closed and not reader.done()
                return sending

            reader = asyncio.create_task(watch())
            attempt = asyncio.create_task(request(index, invitation, dispatch))
            try:
                await asyncio.wait((reader, attempt), return_when=asyncio.FIRST_COMPLETED)
                # Successful consumption also closes the socket. Only the HTTPS
                # response distinguishes acceptance from a lost connection.
                if attempt.done() or sending:
                    return await attempt
                return "withdrawn"
            finally:
                for task in (reader, attempt):
                    task.cancel()
                await asyncio.gather(reader, attempt, return_exceptions=True)
