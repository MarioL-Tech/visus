"""Exercise the persistent client protocol without touching a CEC adapter."""

import asyncio
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

source = Path(__file__).resolve().parents[1] / 'visus/core/cec.py'
spec = importlib.util.spec_from_file_location('visus_cec', source)
cec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cec)


class FakeClient:
    def __init__(self):
        self.stdout = asyncio.StreamReader()
        self.stdin = self
        self.commands = []
        self.returncode = None
        self.respond = True
        self.send('waiting for input')

    def send(self, line):
        self.stdout.feed_data((line + '\n').encode())

    def write(self, data):
        for command in data.decode().splitlines():
            self.commands.append(command)
            if not self.respond:
                continue
            if command == 'self':
                self.send('Addresses controlled by libCEC: 11*')
            if command == 'pow 0':
                self.send('power status: standby')

    def kill(self):
        self.returncode = -9
        self.stdout.feed_eof()

    async def wait(self):
        return self.returncode


class CecTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = FakeClient()
        self.spawn = self.enterContext(patch.object(asyncio, 'create_subprocess_exec', return_value=self.client))
        self.keys = []

        async def key(name):
            self.keys.append(name)

        self.cec = cec.Cec(key)
        self.addAsyncCleanup(self.cec.close)

    async def start(self):
        await self.cec.start()
        await asyncio.sleep(0)
        self.spawn.assert_awaited_once()

    async def test_no_device(self):
        self.client.returncode = 1
        self.client.stdout = asyncio.StreamReader()
        self.client.stdout.feed_data(b'no serial port given. trying autodetect: FAILED\n')
        self.client.stdout.feed_eof()
        await self.start()
        for action in ['status', 'on', 'mute']:
            self.assertFalse((await self.cec.handle(action, {}))['available'])
        self.assertEqual(self.client.commands, [])

    async def test_controls(self):
        await self.start()
        self.assertEqual(self.client.commands, ['self'])
        status = await self.cec.handle('status', {})
        self.assertTrue(status['available'])
        self.assertEqual(status['power'], 'standby')
        for action, commands in [
            ('on', ['on 0']), ('standby', ['standby 0']), ('source', ['as']),
            ('input', ['tx b0:44:34', 'tx b0:45']), ('louder', ['tx b0:44:41', 'tx b0:45']),
            ('quieter', ['tx b0:44:42', 'tx b0:45']), ('mute', ['tx b0:44:43', 'tx b0:45']),
        ]:
            self.client.commands.clear()
            result = await self.cec.handle(action, {})
            self.assertEqual(result['requested'], action)
            self.assertEqual(result['power'], 'unknown')
            self.assertEqual(self.client.commands, commands + ['self'])
        await self.cec.close()
        self.assertIsNotNone(self.client.returncode)

    async def test_keys_only_from_tv_and_addressed_to_visus(self):
        await self.start()
        for packet in ['>> 04:44:04', '>> 5b:44:04', '<< 0b:44:04', '>> 0b:44:40',
                       '>> 0b:44:01', '>> 0b:44:02', '>> 0b:44:03', '>> 0b:44:04',
                       '>> 0b:44:00', '>> 0b:44:00', '>> 0b:45', '>> 0b:44:00',
                       '>> 0b:44:09', '>> 0b:44:0d']:
            self.client.send('TRAFFIC: [           532]\t' + packet)
        await asyncio.sleep(0)
        self.assertEqual(self.keys, ['Up', 'Down', 'Left', 'Right', 'Return', 'Return', 'Home', 'Back'])

    async def test_no_arbitrary_commands(self):
        await self.start()
        for action, payload in [('tx', {}), ('on\nstandby 0', {}), ('input', {'command': 'tx'})]:
            with self.assertRaises(ValueError):
                await self.cec.handle(action, payload)
        self.assertEqual(self.client.commands, ['self'])

    async def test_disconnect_pending_request(self):
        await self.start()
        self.client.respond = False
        query = asyncio.create_task(self.cec.handle('status', {}))
        await asyncio.sleep(0)
        self.assertTrue((await self.cec.handle('mute', {}))['busy'])
        self.client.send('Connection lost - trying to reconnect')
        self.assertFalse((await asyncio.wait_for(query, 1))['available'])
        self.assertFalse((await self.cec.handle('source', {}))['available'])

    async def test_cancel_discards_late_replies(self):
        await self.start()
        self.client.respond = False
        query = asyncio.create_task(self.cec.handle('status', {}))
        await asyncio.sleep(0)
        query.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await query
        self.assertFalse((await self.cec.handle('status', {}))['available'])
        self.assertIsNotNone(self.client.returncode)
