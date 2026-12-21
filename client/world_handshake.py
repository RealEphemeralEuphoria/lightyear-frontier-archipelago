"""Read-only nonce-based live world identity experiment; not a grant adapter."""
import asyncio,os,pathlib,secrets,time

class IdentityError(RuntimeError): pass

def query_world(directory, *, timeout=5, interval=.05):
    """Challenge the game probe and reject stale or partial replies.

    A successful reply confirms what the probe observed at one moment only.
    A future grant must recheck the world on the game thread at execution time.
    This single-slot mailbox supports one client at a time.
    """
    directory=pathlib.Path(directory);directory.mkdir(parents=True,exist_ok=True)
    nonce=secrets.token_hex(16)
    temp=directory/('request.'+nonce+'.tmp');request=directory/'request.tsv';response=directory/'response.tsv'
    try:
        with temp.open('x',encoding='ascii',newline='') as f:
            f.write(nonce+'\n');f.flush();os.fsync(f.fileno())
        os.replace(temp,request)
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try: raw=response.read_bytes()
            except FileNotFoundError: raw=b''
            if raw.endswith(b'\n'):
                try: line=raw.decode('utf8').rstrip('\r\n');received,world=line.split('\t')
                except (UnicodeError,ValueError): pass
                else:
                    if received==nonce:
                        if not world or world=='UNAVAILABLE' or any(c in world for c in '\t\r\n'):
                            raise IdentityError('game has no usable loaded world ID')
                        return world
            time.sleep(interval)
        raise IdentityError('timed out waiting for a fresh game response')
    finally:
        try: temp.unlink()
        except FileNotFoundError: pass


_PROBE_LOCKS: dict[tuple[int, str], asyncio.Lock] = {}


def _probe_lock(directory: pathlib.Path) -> asyncio.Lock:
    key = (id(asyncio.get_running_loop()), str(directory.resolve()))
    lock = _PROBE_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _PROBE_LOCKS[key] = lock
    return lock


async def query_world_async(directory, *, timeout=5, interval=.05):
    """Async identity probe with at most one mailbox request in flight."""
    directory=pathlib.Path(directory)
    async with _probe_lock(directory):
        directory.mkdir(parents=True,exist_ok=True)
        nonce=secrets.token_hex(16)
        temp=directory/('request.'+nonce+'.tmp');request=directory/'request.tsv';response=directory/'response.tsv'
        try:
            with temp.open('x',encoding='ascii',newline='') as f:
                f.write(nonce+'\n');f.flush();os.fsync(f.fileno())
            os.replace(temp,request)
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                try: raw=response.read_bytes()
                except FileNotFoundError: raw=b''
                if raw.endswith(b'\n'):
                    try: line=raw.decode('utf8').rstrip('\r\n');received,world=line.split('\t')
                    except (UnicodeError,ValueError): pass
                    else:
                        if received==nonce:
                            if not world or world=='UNAVAILABLE' or any(c in world for c in '\t\r\n'):
                                raise IdentityError('game has no usable loaded world ID')
                            return world
                await asyncio.sleep(interval)
            raise IdentityError('timed out waiting for a fresh game response')
        finally:
            try: temp.unlink()
            except FileNotFoundError: pass
