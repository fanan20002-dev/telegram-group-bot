"""Run the two local game narrators in a single short-lived, bounded child.

The Telegram process does not import ONNX or retain the generated audio cache.
No network service, bot credentials, group data or user input is sent off-host.
"""
import atexit
import json
import logging
import os
from pathlib import Path
import select
import subprocess
import sys
import threading
import time

LOG = logging.getLogger("groupbot.voice_worker")
IDLE_SECONDS = 90
MAX_RESPONSE = 1_300_000
ENGINES = frozenset({"bank", "million"})
ENV_KEYS = frozenset({
    "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "BANK_NARRATOR_CACHE", "QUIZ_RESULT_VOICE_MODEL",
})


class VoiceWorker:
    def __init__(self, idle=IDLE_SECONDS, argv=None):
        self.idle = idle
        self.argv = argv if argv is not None else (
            sys.executable, str(Path(__file__).resolve()), "--child", str(idle),
        )
        self.process = None
        self.loaded = set()
        self.pending = set()
        self.cooldown = {}
        self.lock = threading.Lock()
        self.warm_lock = threading.Lock()

    def ready(self, engine):
        p = self.process
        return p is not None and p.poll() is None and engine in self.loaded

    def _discard(self, p):
        self.loaded.clear()
        self.process = None
        if p is None:
            return
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdin.close()
        p.stdout.close()

    def close(self):
        with self.lock:
            self._discard(self.process)

    def _start(self):
        self._discard(self.process)
        env = {k: v for k, v in os.environ.items() if k in ENV_KEYS}
        self.process = subprocess.Popen(
            self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env=env, bufsize=0, close_fds=True,
        )
        # Wait off-thread so an idle child never leaves a zombie.
        threading.Thread(target=self.process.wait, daemon=True,
                         name="voice-worker-reaper").start()
        return self.process

    @staticmethod
    def _read(fd, deadline):
        reply = bytearray()
        while len(reply) <= MAX_RESPONSE:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                raise TimeoutError
            chunk = os.read(fd, min(65536, MAX_RESPONSE + 1 - len(reply)))
            if not chunk:
                raise EOFError
            reply.extend(chunk)
            if reply.endswith(b"\n"):
                if len(reply) > MAX_RESPONSE:
                    break
                return json.loads(reply)
        raise ValueError("invalid voice reply")

    def _exchange(self, engine, text=None):
        warmup = text is None
        if not self.lock.acquire(timeout=2.0 if warmup else 0.8):
            return None
        try:
            if self.cooldown.get(engine, 0) > time.monotonic():
                return None
            for attempt in range(2):
                try:
                    p = self.process
                    if p is None or p.poll() is not None:
                        p = self._start()
                    cold = engine not in self.loaded
                    data = json.dumps([engine, text], ensure_ascii=False).encode() + b"\n"
                    if os.write(p.stdin.fileno(), data) != len(data):
                        raise OSError("short voice request")
                    deadline = time.monotonic() + (50 if warmup else (7 if cold else 5))
                    ready, result = self._read(p.stdout.fileno(), deadline)
                    if ready is True:
                        self.loaded.add(engine)
                        self.cooldown.pop(engine, None)
                        return result
                    self.loaded.discard(engine)
                    self.cooldown[engine] = time.monotonic() + 15
                    return None
                except (BrokenPipeError, EOFError):
                    # The idle timeout can expire between poll() and write().
                    self._discard(self.process)
                    if attempt == 0:
                        continue
                    break
                except (OSError, ValueError, TypeError, RecursionError):
                    self._discard(self.process)
                    break
            self.cooldown[engine] = time.monotonic() + 8
            LOG.warning("Local game voice worker unavailable (%s)", engine)
            return None
        finally:
            self.lock.release()

    def warm(self, engine):
        if self.ready(engine):
            return
        with self.warm_lock:
            if engine in self.pending or self.cooldown.get(engine, 0) > time.monotonic():
                return
            self.pending.add(engine)
        def run():
            try:
                self._exchange(engine)
            finally:
                with self.warm_lock:
                    self.pending.discard(engine)
        threading.Thread(target=run, daemon=True, name="voice-worker-warm").start()

    def clip(self, engine, text):
        if engine not in ENGINES or not isinstance(text, str) or not 1 < len(text) <= 330:
            return None
        result = self._exchange(engine, text)
        if result is None and not self.ready(engine):
            self.warm(engine)
        return tuple(result) if engine == "bank" and isinstance(result, list) else result


def _local(engine, text):
    if engine == "bank":
        import bank_narrator as bank
        if bank.STATE is None and time.monotonic() >= bank.NEXT_RETRY and bank.INIT_LOCK.acquire(blocking=False):
            bank._initialize()
        if bank.STATE is None:
            return False, None
        return True, None if text is None else bank._clip(text)
    import million_result_voice as million
    if million._voice is None:
        million._ensure_voice()
    if million._voice is None:
        return False, None
    return True, None if text is None else million._render(text)


def _serve(idle):
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    while select.select([inp], [], [], idle)[0]:
        # Exactly one bounded request can be outstanding.
        data = inp.readline(4096)
        if not data or not data.endswith(b"\n"):
            return
        engine = None
        try:
            engine, text = json.loads(data)
            if engine not in ENGINES or (text is not None and (
                    not isinstance(text, str) or not 1 < len(text) <= 330)):
                raise ValueError("invalid local voice payload")
            response = _local(engine, text)
            frame = json.dumps(response, ensure_ascii=True).encode() + b"\n"
            if len(frame) > MAX_RESPONSE:
                raise ValueError("voice reply too large")
        except (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError):
            LOG.warning("Local game voice request failed")
            frame = b"[false,null]\n"
        try:
            out.write(frame)
            out.flush()
        except BrokenPipeError:
            return


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        _serve(float(sys.argv[2]))
else:
    worker = VoiceWorker()
    atexit.register(worker.close)
