"""One draft film exchange. No Relay connection, authentication or provider here."""
import asyncio
import json
import re
import secrets

import actuarius


def identifier(value, size=32):
    return isinstance(value, str) and len(value) == size and re.fullmatch(r"[a-f0-9]+", value) is not None


def frame(raw, base, expected, extra):
    if not isinstance(raw, bytes) or len(raw) > 16384:
        raise ValueError("Invalid frame size")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=actuarius.unique)
    except (ValueError, RecursionError):
        raise ValueError("Invalid film JSON") from None
    if not isinstance(data, dict) or any(data.get(k) != v for k, v in base.items()):
        raise ValueError("Film binding mismatch")
    if data == {**base, "type": "film.cancel"}:
        return None
    if data.get("type") != expected or set(data) != set(base) | {"type"} | extra:
        raise ValueError("Unexpected film message")
    return data


async def run_once(channel, *, link, origin, tls, target_id, pairing_id, now_ms):
    """Synthetic channel only. See films.md for the required transport guarantees."""
    if not identifier(target_id) or not identifier(pairing_id) or target_id == pairing_id:
        raise ValueError("Invalid TV binding")
    base = dict(v="atrium.films.draft1", request_id="films-" + secrets.token_hex(16),
                target_id=target_id, pairing_id=pairing_id)
    loop = asyncio.get_running_loop()
    sending = False

    def active():
        return not closed.done() and channel.current(target_id, pairing_id, origin) is True

    def encode(kind, **fields):
        return json.dumps({**base, "type": kind, **fields}).encode()

    async def finish(kind, **fields):
        # Best effort only. Never replay a delivery to recover a lost receipt.
        if active():
            try:
                async with asyncio.timeout(1):
                    await channel.send(encode(kind, **fields))
            except OSError:
                pass

    async def request(index, invitation, dispatch):
        nonlocal sending
        cancel = True
        try:
            if not active():
                return "withdrawn"
            async with asyncio.timeout(125):
                raw = await channel.exchange(encode("film.request", mood=index))
            if frame(raw, base, "film.ready", set()) is None:
                cancel = False
                return "declined"
            if not active():
                return "withdrawn"
            start = loop.time()
            async with asyncio.timeout_at(start + 75) as review, invitation() as grant:
                seconds = grant.get("expiresIn")
                if (grant.get("origin") != origin or type(seconds) is not int or not 1 <= seconds <= 90
                        or not active() or loop.time() >= start + seconds):
                    return "refused"
                labels = actuarius.browser_labels(grant["audience"])
                audience = secrets.token_hex(16)
                deadline = start + min(seconds, 75)
                review.reschedule(deadline)
                raw = await channel.exchange(encode("film.audience", audience_id=audience, browsers=labels))
                release = frame(raw, base, "film.release", {"audience_id", "delivery_id", "expires_at_ms", "cards"})
                if release is None:
                    cancel = False
                    return "declined"
                delivery = release["delivery_id"]
                expiry = release["expires_at_ms"]
                now = now_ms()
                if (release["audience_id"] != audience or not identifier(delivery, 16)
                        or type(expiry) is not int or type(now) is not int
                        or not 1 <= expiry - now <= 10000):
                    raise ValueError("Invalid film release")
                cutoff = min(deadline, loop.time() + (expiry - now) / 1000)
                cards = actuarius.suggestions(json.dumps({"cards": release["cards"]}, ensure_ascii=False))

                def can_dispatch():
                    nonlocal sending
                    current = now_ms()
                    sending = (type(current) is int and now <= current < expiry and loop.time() < cutoff
                               and active() and dispatch())
                    return sending

                # Dispatch has its own cutoff. Do not lose the HTTPS result
                # just because the review window ends during the POST.
                review.reschedule(None)
                cancel = False
                status = await actuarius._post_cards(origin, tls, grant, cards, can_dispatch)
                await finish("film.receipt", audience_id=audience, delivery_id=delivery, status=status)
                return status
        finally:
            if cancel:
                await finish("film.cancel")

    closed = asyncio.create_task(channel.wait_closed())
    broker = None
    try:
        if not active():
            return "withdrawn"
        broker = asyncio.create_task(actuarius._broker(None, link, origin, tls, request))
        await asyncio.wait((closed, broker), return_when=asyncio.FIRST_COMPLETED)
        if broker.done() or sending:
            return await broker
        return "withdrawn"
    finally:
        tasks = [closed] if broker is None else [closed, broker]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
