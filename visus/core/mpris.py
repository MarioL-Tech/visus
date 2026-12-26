"""Control one live, directly launched MPRIS owner. No activation or key fallback."""
import asyncio
import os

from dbus_next import Message, MessageFlag, MessageType
from dbus_next.aio import MessageBus

DAEMON = "org.freedesktop.DBus"
PROPERTIES = "org.freedesktop.DBus.Properties"
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
PREFIX = "org.mpris.MediaPlayer2."
COMMANDS = {
    "playpause": ("PlayPause", "CanPlay", "CanPause"),
    "play": ("Play", "CanPlay"),
    "pause": ("Pause", "CanPause"),
    "previous": ("Previous", "CanGoPrevious"),
    "next": ("Next", "CanGoNext"),
    "forward": ("Seek", "CanSeek"),
    "rewind": ("Seek", "CanSeek"),
}


class PlaybackError(RuntimeError):
    def __init__(self, attempted=False):
        super().__init__("Playback result unknown · check the player" if attempted
                         else "Control unavailable · use the player")


class Player:
    """One bus connection: a unique name is only meaningful on that bus."""

    def __init__(self, apps):
        self.apps = apps
        self.process = apps.process
        self.app = apps.active
        self.bus = None
        self.owner = None
        self.lost = False
        self.states = asyncio.StreamReader()
        self.disconnected = None
        self.attempted = False

    def live(self):
        return (not self.lost and self.apps.process is self.process and self.apps.active == self.app
                and not self.apps.full_browser and self.apps.player_alive())

    async def close(self):
        if self.bus:
            self.bus.disconnect()
            if self.disconnected:
                await self.disconnected
            self.bus = None

    async def monitor(self):
        try:
            await self.bus.wait_for_disconnect()
        except Exception:
            pass
        self.lost = True
        self.states.feed_eof()

    async def call(self, destination, interface, member, signature="", body=None, result=""):
        reply = await self.bus.call(Message(
            destination=destination, flags=MessageFlag.NO_AUTOSTART,
            path="/org/freedesktop/DBus" if destination == DAEMON else PATH,
            interface=interface, member=member, signature=signature, body=body or []))
        if (reply.message_type != MessageType.METHOD_RETURN or reply.sender != destination
                or reply.signature != result):
            raise PlaybackError()
        if result:
            return reply.body[0]

    async def lookup(self, member, name, result):
        return await self.call(DAEMON, DAEMON, member, "s", [name], result)

    async def resolve(self):
        if self.app == "jellyfin":
            # Qt packaging can change the name. Never infer a delegate from
            # its name, window, parent or order; require one same-PID player.
            names = await self.call(DAEMON, DAEMON, "ListNames", result="as")
            candidates = [s for s in names if s.startswith(PREFIX)]
        else:
            expected = PREFIX + f"chromium.instance{self.process.pid}"
            if not await self.lookup("NameHasOwner", expected, "b"):
                return None
            candidates = [expected]
        matches = []
        for name in candidates:
            owner = await self.lookup("GetNameOwner", name, "s")
            if not owner.startswith(":"):
                raise PlaybackError()
            if await self.lookup("GetConnectionUnixProcessID", owner, "u") == self.process.pid:
                matches.append((name, owner))
        if len(matches) != 1:
            raise PlaybackError()
        return matches[0]

    def signal(self, message):
        if message.message_type != MessageType.SIGNAL or self.lost:
            return
        if (message.sender == DAEMON and message.interface == DAEMON
                and message.member == "NameOwnerChanged" and message.body[0] == self.name):
            self.lost = True
            self.states.feed_eof()
        elif (message.sender == self.owner and message.path == PATH and message.interface == PROPERTIES
              and message.member == "PropertiesChanged" and message.signature == "sa{sv}as"
              and message.body[0] == PLAYER):
            status = message.body[1].get("PlaybackStatus")
            if status is not None:
                self.status(status)
            elif "PlaybackStatus" in message.body[2]:
                self.lost = True
                self.states.feed_eof()

    def status(self, value):
        if self.lost:
            return
        if value.signature != "s" or value.value not in ("Playing", "Paused"):
            self.lost = True
            self.states.feed_eof()
        else:
            self.states.feed_data(value.value.encode() + b"\n")

    async def get(self, name):
        return await self.call(self.owner, PROPERTIES, "Get", "ss", [PLAYER, name], "v")

    async def open(self, watch=False):
        if not self.live():
            raise PlaybackError()
        address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        if not address or not address.startswith("unix:"):
            raise PlaybackError()
        self.bus = MessageBus(bus_address=address)
        await self.bus.connect()
        self.disconnected = asyncio.create_task(self.monitor())
        match = await self.resolve()
        if not match:
            return False
        self.name, self.owner = match
        self.bus.add_message_handler(self.signal)
        await self.lookup("AddMatch", f"type='signal',sender='{DAEMON}',interface='{DAEMON}',"
                          f"member='NameOwnerChanged',arg0='{self.name}'", "")
        if watch:
            await self.lookup("AddMatch", f"type='signal',sender='{self.owner}',interface='{PROPERTIES}',"
                              f"path='{PATH}',member='PropertiesChanged',arg0='{PLAYER}'", "")
            self.status(await self.get("PlaybackStatus"))
            await self.verify()
        return True

    async def verify(self):
        if await self.resolve() != (self.name, self.owner) or not self.live():
            raise PlaybackError()

    async def send(self, command, current):
        method, *flags = COMMANDS[command]
        for name in ("CanControl", *flags):
            value = await self.get(name)
            if value.signature != "b" or value.value is not True:
                raise PlaybackError()
        await self.verify()
        if not current():
            raise PlaybackError()
        # Never dispatch to the transferable MPRIS name. A late owner
        # switch cannot retarget this call. No retry after this boundary.
        seek = method == "Seek"
        offset = 10_000_000 if command == "forward" else -10_000_000
        self.attempted = True
        await self.call(self.owner, PLAYER, method, "x" if seek else "", [offset] if seek else [])


async def dispatch(apps, command, current):
    player = Player(apps)
    try:
        async with asyncio.timeout(3):
            if not await player.open():
                raise PlaybackError()
            await player.send(command, current)
    except Exception:
        raise PlaybackError(player.attempted) from None
    finally:
        await player.close()
