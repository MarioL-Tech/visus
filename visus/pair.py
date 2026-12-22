"""One foreground BlueZ pairing attempt. Never register as the default agent."""

import asyncio
import re
import sys

from dbus_next import BusType, DBusError
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method


class PairingAgent(ServiceInterface):
    def __init__(self, device, replies):
        super().__init__("org.bluez.Agent1")
        self.device = device
        self.replies = replies
        self.closed = False
        self.pending = None

    def check(self, path):
        if self.closed or path != self.device:
            raise DBusError("org.bluez.Error.Rejected", "Device not selected")

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):
        self.check(device)
        print(f"Enter {passkey:06d} on the accessory", flush=True)

    @method()
    def DisplayPinCode(self, device: "o", pin: "s"):
        self.check(device)
        print(f"Enter {pin} on the accessory", flush=True)

    async def confirm(self, device, prompt):
        self.check(device)
        if self.pending is not None:
            raise DBusError("org.bluez.Error.Rejected", "Another confirmation is pending")
        print("confirm:" + prompt, flush=True)
        self.pending = asyncio.create_task(self.replies.readline())
        try:
            reply = await self.pending
        except asyncio.CancelledError:
            if not self.closed:
                raise
            reply = None
        finally:
            self.pending = None
        if self.closed or reply != b"yes\n":
            raise DBusError("org.bluez.Error.Rejected", "Pairing cancelled")

    @method()
    async def RequestConfirmation(self, device: "o", passkey: "u"):
        await self.confirm(device, f"Does {passkey:06d} match the accessory?")

    @method()
    async def RequestAuthorization(self, device: "o"):
        await self.confirm(device, "Allow pairing with this accessory?")

    def close(self):
        # This process owns one pairing attempt. Never carry a response
        # across a BlueZ cancellation, even if the read just completed.
        self.closed = True
        if self.pending is not None:
            self.pending.cancel()

    @method()
    def Cancel(self):
        self.close()

    @method()
    def Release(self):
        self.close()


async def pair(path):
    if not re.fullmatch(r"/org/bluez/hci[0-9]+/dev_(?:[A-F0-9]{2}_){5}[A-F0-9]{2}", path):
        raise ValueError("Invalid BlueZ path")
    replies = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(replies), sys.stdin
    )
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()

    async def interface(node, name):
        info = await bus.introspect("org.bluez", node)
        return bus.get_proxy_object("org.bluez", node, info).get_interface(name)

    try:
        manager = await interface("/org/bluez", "org.bluez.AgentManager1")
        device = await interface(path, "org.bluez.Device1")
        bus.export("/visus", PairingAgent(path, replies))
        await manager.call_register_agent("/visus", "DisplayYesNo")
        await device.call_pair()
    finally:
        # BlueZ releases this client's agent when the bus connection closes.
        bus.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(asyncio.wait_for(pair(sys.argv[1]), timeout=60))
    except (TimeoutError, DBusError, OSError, ValueError):
        sys.exit(1)
