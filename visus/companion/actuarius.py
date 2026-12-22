"""Trusted computer only. No listener, credentials on disk or TV-side imports."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import re
import secrets
import ssl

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


async def recommend(mood, preference, *, turn, origin, tls, invitation, review):
    """One attempt. The authenticated owner reviews privately, never on the TV."""
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin)
            or not tls.check_hostname or tls.verify_mode != ssl.CERT_REQUIRED):
        raise ValueError("A verified, preconfigured Visus origin is required")
    cards = await ask(mood, preference, turn)
    # The broker owns grant acquisition and scoped cleanup. The model never
    # sees the target, the invitation, the paired browser IDs or the decision.
    async with invitation() as grant:
        if grant["origin"] != origin or grant["expiresIn"] != 90:
            raise ValueError("Unexpected TV invitation")
        preview = Preview(origin, tuple(grant["audience"]), cards)
        async with asyncio.timeout(75):
            if await review(preview) is not True:
                return "declined"
        payload = {"cards": [{"title": title, "reason": reason} for title, reason in cards]}
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as client:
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


async def listen_once(socket, *, authorize, turn, origin, tls, review):
    """Local trial only. Never forward the TV's general Unix socket to a PC.

    The private host must authorize the actual mood before any provider turn.
    TV selection alone is not consent: it could come from a paired remote.
    """
    async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=str(socket))) as client:
        async with client.ws_connect("http://localhost/api/v1/assistant/films",
                                     max_msg_size=16384) as ws:
            first = await ws.receive()
            if first.type != aiohttp.WSMsgType.TEXT:
                return "withdrawn"
            index = first.json()["mood"]
            if type(index) is not int or index not in range(len(MOODS)):
                raise ValueError("Invalid TV mood")
            mood = MOODS[index]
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
                    grant.set_result(message.json())

            async def decide(preview):
                nonlocal sending
                sending = await review(preview) is True and not ws.closed
                return sending

            async def work():
                async with asyncio.timeout(25):
                    preference = await authorize(mood)
                if preference is None:
                    return "declined"
                return await recommend(mood, preference, turn=turn, origin=origin, tls=tls,
                                       invitation=invitation, review=decide)

            reader = asyncio.create_task(watch())
            attempt = asyncio.create_task(work())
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
