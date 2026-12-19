"""One unprivileged libCEC playback client for Visus Core."""

import asyncio
import logging
import re
from contextlib import suppress


# Only User Control Pressed / Released frames from the TV (logical address 0).
FRAME = re.compile(r"TRAFFIC:\s*\[\s*\d+\]\s*>> 0([48b]):(?:44:([0-9a-f]{2})|45)", re.I)
ADDRESS = re.compile(r"Addresses controlled by libCEC: (4|8|11)\*?")
KEYS = {
    '00': 'Return', '01': 'Up', '02': 'Down', '03': 'Left', '04': 'Right',
    '09': 'Home', '0d': 'Back', '91': 'Back',
}
COMMANDS = {'status': 'pow 0', 'on': 'on 0', 'standby': 'standby 0', 'source': 'as'}
TV_KEYS = {'louder': '41', 'quieter': '42', 'mute': '43', 'input': '34'}


class Cec:
    def __init__(self, on_key):
        self.on_key = on_key
        self._task = None
        self._client = None
        self._address = None
        self._reply = None
        self._power = 'unknown'
        self._busy = asyncio.Lock()

    async def start(self):
        if self._task is None:
            self._task = asyncio.create_task(self._supervise())

    async def close(self):
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _supervise(self):
        while True:
            try:
                # Autodetect the first supported adapter. No auto-wake or automatic
                # source switch. Log only traffic; never forward raw logs to clients.
                proc = await asyncio.create_subprocess_exec(
                    'cec-client', '-t', 'p', '-o', 'Visus', '-aw', '0', '-d', '8',
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await self._listen(proc)
                finally:
                    self._client = self._address = None
                    self._power = 'unknown'
                    if self._reply and not self._reply.done():
                        self._reply.set_result(False)
                    if proc.returncode is None:
                        with suppress(ProcessLookupError):
                            proc.kill()
                    await proc.wait()
            except (OSError, ValueError, TimeoutError):
                pass  # Missing package, no adapter, permissions, or disconnected.
            await asyncio.sleep(15)

    async def _listen(self, proc):
        # `self` returns the assigned address in decimal. Only accept keys
        # directed to us, even if other playback devices share this bus.
        async with asyncio.timeout(25):
            while line := await proc.stdout.readline():
                if line.strip() == b'waiting for input':
                    proc.stdin.write(b'self\n')
                match = ADDRESS.fullmatch(line.decode(errors='replace').strip())
                if match:
                    self._address = format(int(match[1]), 'x')
                    break
            else:
                return
        self._client = proc
        held = None
        last = 0
        async for raw in proc.stdout:
            line = raw.decode(errors='replace').strip()
            if line.startswith('Connection lost'):
                return
            if line.startswith('Addresses controlled by libCEC:'):
                match = ADDRESS.fullmatch(line)
                if not match or format(int(match[1]), 'x') != self._address:
                    return
                if self._reply and not self._reply.done():
                    self._reply.set_result(True)
            elif line.startswith('power status: '):
                self._power = line.removeprefix('power status: ')
            frame = FRAME.fullmatch(line.lower())
            if not frame or frame[1] != self._address:
                continue
            key = KEYS.get(frame[2])
            now = asyncio.get_running_loop().time()
            if key and key == held:
                # Never auto-repeat a confirmation. Recover if release was lost.
                if key in ('Return', 'Home', 'Back') and now - last < 0.6:
                    last = now
                    continue
                if now - last < 0.13:
                    continue
            held, last = key, now
            if key:
                try:
                    async with asyncio.timeout(1):
                        await self.on_key(key)
                except Exception:
                    logging.exception('CEC key delivery failed')

    async def handle(self, action: str, data: dict) -> dict:
        if data != {} or (action not in COMMANDS and action not in TV_KEYS):
            raise ValueError('Invalid HDMI-CEC request')
        unavailable = {'available': False, 'power': 'unknown'}
        if self._busy.locked():
            return {'available': self._client is not None, 'power': self._power, 'busy': True}
        async with self._busy:
            proc = self._client
            if not proc or proc.returncode is not None:
                return unavailable
            if action in TV_KEYS:
                # User Control Pressed must be paired with User Control Released.
                header = self._address + '0'
                command = f'tx {header}:44:{TV_KEYS[action]}\ntx {header}:45'
            else:
                command = COMMANDS[action]
            if action in ('status', 'on', 'standby'):
                self._power = 'unknown'
            # `self` acts as an ordered completion marker, not a TV acknowledgement.
            self._reply = asyncio.get_running_loop().create_future()
            try:
                proc.stdin.write((command + '\nself\n').encode())
                if not await asyncio.wait_for(self._reply, timeout=6):
                    return unavailable
                return {'available': True, 'power': self._power, 'requested': action}
            except (OSError, TimeoutError):
                return unavailable
            finally:
                # Discard the whole stream on timeout/cancellation so a late
                # response cannot be mistaken for completion of a new request.
                if not self._reply.done() or self._reply.cancelled():
                    self._client = None
                    with suppress(ProcessLookupError):
                        proc.kill()
                self._reply = None
