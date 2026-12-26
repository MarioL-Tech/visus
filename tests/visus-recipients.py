"""Actual owner PIDs, private bus, fake methods only. No desktop or audio."""
from visus_display import PRODUCT, require_private

require_private()
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
from unittest.mock import patch

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.constants import RequestNameReply

sys.path.insert(0, str(PRODUCT / "core"))
import mpris
from server import Core


async def fake(directory, mode, label):
    root = Path(directory)
    name = mpris.PREFIX + ("FixtureQt" if mode.startswith("qt") else f"chromium.instance{os.getpid()}")
    primary = await MessageBus().connect()
    replacement = await MessageBus().connect()
    playing = True

    def state(value):
        nonlocal playing
        playing = value
        if value:
            (root / (label + ".playing")).touch()
        props = {"PlaybackStatus": Variant("s", "Playing" if value else "Paused")}
        primary.send(Message.new_signal(mpris.PATH, mpris.PROPERTIES, "PropertiesChanged",
                                        "sa{sv}as", [mpris.PLAYER, props, []]))

    async def replace(reply):
        await primary.release_name(name)
        assert await replacement.request_name(name) == RequestNameReply.PRIMARY_OWNER
        (root / "replaced").touch()
        await primary.send(reply)

    def handle(message):
        if message.message_type != MessageType.METHOD_CALL or message.path != mpris.PATH:
            return
        if message.interface == mpris.PROPERTIES and message.member == "Get":
            interface, key = message.body
            assert interface == mpris.PLAYER
            value = Variant("b", mode != "unsupported" or key != "CanGoNext")
            if key == "PlaybackStatus":
                value = Variant("s", "Playing" if playing else "Paused")
            reply = Message.new_method_return(message, "v", [value])
            if mode == "replace" and key == "CanControl":
                asyncio.create_task(replace(reply))
                return True
            return reply
        if message.interface == mpris.PLAYER:
            record = [message.member, message.body, message.destination == primary.unique_name]
            with (root / label).open("a") as out:
                print(json.dumps(record), file=out)
            if mode == "lost":
                primary.disconnect()
                return True
            if mode == "timeout":
                return True
            if mode == "error":
                return Message.new_error(message, "org.freedesktop.DBus.Error.Failed", "Fixture")
            if message.member == "Pause":
                state(False)
            return Message.new_method_return(message)

    primary.add_message_handler(handle)
    replacement.add_message_handler(handle)
    if mode != "absent":
        assert await primary.request_name(name) == RequestNameReply.PRIMARY_OWNER
    if mode == "qt-ambiguous":
        await replacement.request_name(mpris.PREFIX + "SecondQt")
    asyncio.get_running_loop().add_signal_handler(signal.SIGUSR1, state, True)
    (root / (label + ".ready")).touch()
    await asyncio.Event().wait()


async def until(condition):
    async with asyncio.timeout(3):
        while not condition():
            await asyncio.sleep(.01)


async def exercise(root):
    core = Core(root, root)
    media = core.media
    other = await MessageBus().connect()
    unwanted = []

    def observe(message):
        if message.message_type == MessageType.METHOD_CALL:
            unwanted.append(message.member)
            return Message.new_method_return(message)

    other.add_message_handler(observe)
    await other.request_name(mpris.PREFIX + "chromium.instance999999")
    count = 0

    async def launch(app, mode="normal"):
        nonlocal count
        count += 1
        label = f"player{count}"
        await media.apps._stop()
        await media.apps._start(app, [sys.executable, "-sB", __file__, str(root), mode, label],
                                asyncio.subprocess.DEVNULL, False, startup=.02)
        await until((root / (label + ".ready")).exists)
        assert media.apps.player_alive()

        def records():
            path = root / label
            return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []

        return records

    async def phone(command, expect=None):
        state = await core.handle("remote.state", {}, False)
        try:
            result = await core.handle("remote.media", {"command": command, "mediaView": state["mediaView"]}, False)
        except mpris.PlaybackError as exc:
            assert expect and expect in str(exc), (command, expect, str(exc))
            assert str(exc) == core.overlay("status", {})["overlay"]["text"]
        else:
            assert not expect, (command, expect)
            return result
        finally:
            assert not unwanted

    try:
        records = await launch("joyn")
        for command in ("playpause", "previous", "next", "rewind", "forward"):
            await phone(command)
        assert records() == [[method, args, True] for method, args in (
            ("PlayPause", []), ("Previous", []), ("Next", []), ("Seek", [-10000000]), ("Seek", [10000000]))]
        records = await launch("youtube")
        assert "timeline" in (await phone("forward"))["seekHint"] and not records()
        records = await launch("jellyfin", "qt")
        await phone("playpause")
        assert records() == [["PlayPause", [], True]]
        records = await launch("jellyfin", "qt-ambiguous")
        await phone("playpause", "unavailable")
        assert not records()
        print("Unique Chromium, Qt, all five methods, timeline hint and ambiguous Qt passed")

        records = await launch("joyn", "absent")
        await phone("playpause", "unavailable")
        # A real but wrong PID now owns the exact expected name.
        await other.request_name(mpris.PREFIX + f"chromium.instance{media.apps.process.pid}")
        await phone("playpause", "unavailable")
        assert not records()
        records = await launch("joyn", "replace")
        await phone("playpause", "unavailable")
        assert (root / "replaced").exists() and not records()
        records = await launch("joyn", "unsupported")
        await phone("next", "unavailable")
        assert not records()
        await phone("previous")
        assert records() == [["Previous", [], True]]
        print("Absent, wrong-PID namesake, same-PID new owner and capability refusal passed")

        records = await launch("spotify")
        original = mpris.Player.get
        for change in ("role", "view", "exit"):
            async def interrupt(player, key):
                value = await original(player, key)
                if key == "CanPause":
                    if change == "role":
                        media.parked = True
                    elif change == "view":
                        core.invalidate_phone_media()
                    else:
                        player.process.terminate()
                        await player.process.wait()
                return value

            with patch.object(mpris.Player, "get", interrupt):
                await phone("playpause", "unavailable")
            assert not records()
            media.parked = False
        assert not media.apps.player_alive()
        print("Role, phone revision and launch loss during discovery: no method")

        for mode in ("error", "lost", "timeout"):
            records = await launch("joyn", mode)
            await phone("playpause", "unknown")
            assert records() == [["PlayPause", [], True]]
        print("Error, disconnect and timeout after dispatch: Unknown, one method, no retry")

        music = await launch("spotify")
        await core.handle("app.home", {}, True)
        pid = media.spotify_pid
        for command in ("play", "pause"):
            await core.handle("spotify.control", {"pid": pid, "command": command}, True)
        assert music() == [["Play", [], True], ["Pause", [], True]]
        media.apps.process.send_signal(signal.SIGUSR1)
        await until((root / f"player{count}.playing").exists)
        await media.hold_music()
        assert media.held and music()[-1] == ["Pause", [], True] and len(music()) == 3
        media.held.process.send_signal(signal.SIGUSR1)
        await until(lambda: len(music()) == 4)
        assert music()[-1] == ["Pause", [], True]
        records = await launch("joyn", "absent")
        await phone("playpause", "unavailable")
        assert len(music()) == 4 and not records()
        records = await launch("joyn")
        await phone("playpause")
        assert len(music()) == 4 and records() == [["PlayPause", [], True]]
        await phone("stop")
        assert media.spotify_pid == pid and len(music()) == 4
        await phone("stop")
        assert not media.spotify_pid and not unwanted
        print("Parked direction, held pause/re-pause, foreground isolation and Stop passed")
    finally:
        await media.home()
        other.disconnect()
        await other.wait_for_disconnect()


async def main():
    assert not os.getenv("DBUS_SESSION_BUS_ADDRESS")
    with tempfile.TemporaryDirectory() as path:
        root = Path(path)
        address = f"unix:path={root}/bus"
        config = root / "bus.conf"
        config.write_text(f"""<busconfig><type>session</type><listen>{address}</listen>
<policy context="default"><allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/></policy>
</busconfig>""")
        daemon = await asyncio.create_subprocess_exec("dbus-daemon", "--nofork", "--config-file=" + str(config),
                                                      "--print-address=1", stdout=asyncio.subprocess.PIPE)
        try:
            assert (await asyncio.wait_for(daemon.stdout.readline(), 2)).decode().split(",")[0] == address
            with patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address), patch("server.run", return_value=""), \
                    patch("media.move_spotify"), patch("media.run") as helper, patch("apps.Apps._status", return_value={}):
                await exercise(root)
                helper.assert_not_awaited()
        finally:
            daemon.terminate()
            await daemon.wait()


if __name__ == "__main__":
    asyncio.run(fake(*sys.argv[1:]) if len(sys.argv) > 1 else main())
