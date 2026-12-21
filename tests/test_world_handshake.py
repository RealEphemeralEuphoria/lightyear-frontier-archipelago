import asyncio
import pathlib
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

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


class FakeSnapshot:
    def __init__(self, *args, world_id='world-a'):
        self.value = SimpleNamespace(world_id=world_id)
    def __call__(self):
        return self.value


class BridgeProbeCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelling_bridge_startup_does_not_wait_for_worker(self):
        from prototype_bridge import run_once
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(save=pathlib.Path(tmp) / 'save', identity_dir=pathlib.Path(tmp) / 'id')
            async def slow_probe(directory, **kwargs):
                await asyncio.sleep(0.5)
                return 'world-a'
            with mock.patch('prototype_bridge.DiscoverySnapshot', FakeSnapshot), \
                 mock.patch('prototype_bridge.query_world_async', slow_probe):
                task = asyncio.create_task(run_once(args))
                await asyncio.sleep(0.02)
                started = asyncio.get_running_loop().time()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                self.assertLess(asyncio.get_running_loop().time() - started, 0.1)

    async def test_executor_cleanup_uses_exception_type_not_task_cancelling(self):
        from prototype_bridge import _NonBlockingExecutor
        executor = _NonBlockingExecutor()
        await executor.__aenter__()
        error = asyncio.CancelledError()
        with mock.patch('prototype_bridge.asyncio.current_task', return_value=object()):
            await executor.__aexit__(type(error), error, None)

    async def test_worker_shutdown_runs_off_event_loop(self):
        from grant_dispatch import WorldMismatch
        from prototype_bridge import run_once
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(save=pathlib.Path(tmp) / 'save', identity_dir=pathlib.Path(tmp) / 'id')
            async def probe(directory, **kwargs):
                return 'other-world'
            def slow_shutdown(self, *args, **kwargs):
                time.sleep(0.15)
            ticks = 0
            stop = False
            async def ticker():
                nonlocal ticks
                while not stop:
                    ticks += 1
                    await asyncio.sleep(0.005)
            with mock.patch('prototype_bridge.DiscoverySnapshot', FakeSnapshot), \
                 mock.patch('prototype_bridge.query_world_async', probe), \
                 mock.patch('prototype_bridge.concurrent.futures.ThreadPoolExecutor.shutdown', slow_shutdown):
                timer = asyncio.create_task(ticker())
                try:
                    with self.assertRaises(WorldMismatch):
                        await run_once(args)
                finally:
                    stop = True
                    await timer
            self.assertGreater(ticks, 2)


if __name__ == '__main__':
    unittest.main()
