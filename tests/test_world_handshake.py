import asyncio
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from world_handshake import IdentityError, query_world_async


class AsyncWorldProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_waits_without_blocking_event_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / 'identity'
            ticks = 0
            stop = False

            async def ticker():
                nonlocal ticks
                while not stop:
                    ticks += 1
                    await asyncio.sleep(0.005)

            task = asyncio.create_task(ticker())
            try:
                with self.assertRaises(IdentityError):
                    await query_world_async(directory, timeout=0.06, interval=0.01)
            finally:
                stop = True
                await task
            self.assertGreater(ticks, 2)

    async def test_probe_returns_matching_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / 'identity'
            stop = False

            async def responder():
                while not stop:
                    request = directory / 'request.tsv'
                    try:
                        nonce = request.read_text(encoding='ascii').strip()
                    except OSError:
                        await asyncio.sleep(0.005)
                        continue
                    tmpfile = directory / 'response.tmp'
                    tmpfile.write_text(nonce + '\tworld-a\n', encoding='utf8')
                    tmpfile.replace(directory / 'response.tsv')
                    await asyncio.sleep(0.005)

            task = asyncio.create_task(responder())
            try:
                self.assertEqual(await query_world_async(directory, timeout=1, interval=0.01), 'world-a')
            finally:
                stop = True
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


if __name__ == '__main__':
    unittest.main()
