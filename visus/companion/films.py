"""One draft film exchange. No Relay connection, authentication or provider here."""
import asyncio
import json
import math
import re
import secrets
import time
from typing import NamedTuple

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


class _Stamp(NamedTuple):
    awake: float
    boot_ns: int


def _review_time(loop, previous=None):
    """Local clocks only. Neither can replace missing or regressing evidence."""
    try:
        awake = loop.time()
        elapsed = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        if (type(awake) not in (int, float) or not math.isfinite(awake) or awake < 0
                or type(elapsed) is not int or elapsed < 0):
            return None
    except (AttributeError, OSError, TypeError, ValueError, OverflowError):
        return None
    if previous is not None and (awake < previous.awake or elapsed < previous.boot_ns):
        return None
    return _Stamp(awake, elapsed)


async def run_once(channel, *, origin, target_id, pairing_id, now_ms, link=None, tls=None, acquire=None):
    """See films.md for transport guarantees. Only a synthetic channel exists today."""
    if acquire is not None and (link is not None or tls is not None):
        raise ValueError("Choose only one ticket source")
    if not identifier(target_id) or not identifier(pairing_id) or target_id == pairing_id:
        raise ValueError("Invalid TV binding")
    base = dict(v="atrium.films.draft1", request_id="films-" + secrets.token_hex(16),
                target_id=target_id, pairing_id=pairing_id)
    loop = asyncio.get_running_loop()
    sending = False
    pending = None
    finishing = False

    def active():
        return not closed.done() and channel.current(target_id, pairing_id, origin) is True

    def encode(kind, **fields):
        return json.dumps({**base, "type": kind, **fields}).encode()

    class Withdrawn(Exception):
        pass

    async def exchange(message, validate):
        nonlocal pending
        pending = validate
        try:
            raw = await channel.exchange(message)
        except EOFError as error:
            # Only a clean boundary EOF on the Relay channel is withdrawal.
            # IncompleteReadError is also an EOFError, but is not clean.
            if type(error) is EOFError and channel.current(target_id, pairing_id, origin) is False:
                raise Withdrawn from None
            raise
        finally:
            pending = None
        return validate(raw)

    def ready(raw):
        return frame(raw, base, "film.ready", set())

    async def finish(kind, **fields):
        # Best effort only. Never replay a delivery to recover a lost receipt.
        if active():
            try:
                async with asyncio.timeout(1):
                    await channel.send(encode(kind, **fields))
            except (OSError, EOFError, ValueError):
                # A terminal notification cannot undo delivery or replace
                # the original failure that triggered cancellation.
                pass

    async def request(index, invitation, dispatch):
        nonlocal sending, finishing
        cancel = True
        try:
            if not active():
                return "withdrawn"
            async with asyncio.timeout(125):
                response = await exchange(encode("film.request", mood=index), ready)
            if response is None:
                cancel = False
                return "declined"
            if not active():
                return "withdrawn"
            start = _review_time(loop)
            if start is None:
                return "refused"
            async with asyncio.timeout_at(start.awake + 75) as review, invitation() as grant:
                seconds = grant.get("expiresIn")
                if (grant.get("origin") != origin or type(seconds) is not int or not 1 <= seconds <= 90
                        or not active()):
                    return "refused"
                limit = min(seconds, 75)
                deadline = start.awake + limit
                until_ns = start.boot_ns + limit * 1_000_000_000
                granted = _review_time(loop, start)
                if granted is None or granted.awake >= deadline or granted.boot_ns >= until_ns:
                    return "refused"
                labels = actuarius.browser_labels(grant["audience"])
                audience = secrets.token_hex(16)
                review.reschedule(deadline)

                def release(raw):
                    fields = {"audience_id", "delivery_id", "expires_at_ms", "cards"}
                    row = frame(raw, base, "film.release", fields)
                    if row is None:
                        return None
                    expiry = row["expires_at_ms"]
                    released = _review_time(loop, offered)
                    now = now_ms()
                    if (row["audience_id"] != audience or not identifier(row["delivery_id"], 16)
                            or type(expiry) is not int or type(now) is not int
                            or not 1 <= expiry - now <= 10000):
                        raise ValueError("Invalid film release")
                    cards = actuarius.suggestions(json.dumps({"cards": row["cards"]}, ensure_ascii=False))
                    return row["delivery_id"], cards, now, expiry, released

                # The timeout callback may still be queued when the invitation
                # resumes. Check both clocks at the actual audience handoff.
                message = encode("film.audience", audience_id=audience, browsers=labels)
                offered = _review_time(loop, granted)
                if offered is None or offered.awake >= deadline or offered.boot_ns >= until_ns:
                    return "refused"
                response = await exchange(message, release)
                if response is None:
                    cancel = False
                    return "declined"
                if not active() and channel.closed_reply() is not None:
                    return "withdrawn"
                delivery, cards, now, expiry, released = response

                def can_dispatch():
                    nonlocal sending
                    if released is None or not active():
                        return False
                    current = now_ms()
                    if type(current) is not int or not now <= current < expiry:
                        return False
                    # The release can shorten, never renew, the review. Spend
                    # its original remaining duration on both local clocks.
                    ttl = expiry - now
                    cutoff = min(deadline, released.awake + ttl / 1000)
                    cutoff_ns = min(until_ns, released.boot_ns + ttl * 1_000_000)
                    stamp = _review_time(loop, released)
                    sending = (stamp is not None and stamp.awake < cutoff and stamp.boot_ns < cutoff_ns
                               and dispatch())
                    return sending

                # Dispatch has its own cutoff. Do not lose the HTTPS result
                # just because the review window ends during the POST.
                review.reschedule(None)
                cancel = False
                status = await actuarius._post_cards(origin, tls, grant, cards, can_dispatch)
                await finish("film.receipt", audience_id=audience, delivery_id=delivery, status=status)
                return status
        except Withdrawn:
            cancel = False
            return "withdrawn"
        finally:
            finishing = True
            if cancel:
                await finish("film.cancel")

    async def connect():
        nonlocal link, tls
        if not active():
            return "withdrawn"
        if acquire is not None:
            # Keep the existing channel loss watcher active during handoff.
            link, tls = await acquire()
            if not active():
                return "withdrawn"
        return await actuarius._broker(None, link, origin, tls, request)

    closed = asyncio.create_task(channel.wait_closed())
    broker = asyncio.create_task(connect())
    try:
        await asyncio.wait((closed, broker), return_when=asyncio.FIRST_COMPLETED)
        if sending:
            # The POST is committed. A lost receipt cannot change its result.
            return await broker
        if closed.done():
            # A protocol or transport failure is not a clean withdrawal,
            # even if both tasks finished before the loop resumed.
            closed.result()
        if broker.done() or finishing:
            # The request is settled; the TV socket may still be closing.
            return await broker
        if pending is not None:
            # Clean EOF can beat exchange() even after a complete frame.
            # Validate it synchronously, but never proceed to another stage.
            raw = channel.closed_reply()
            if raw is not None and pending(raw) is None:
                return "declined"
        return "withdrawn"
    finally:
        tasks = [closed, broker]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
