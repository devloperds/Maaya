"""Runs the automated checks and prints PASS/FAIL. Run: python tests/check_all.py"""
import asyncio
import subprocess
import sys
from pathlib import Path

import sounddevice as sd
from websockets.asyncio.client import connect

from voice_agent.config import load_settings
from voice_agent.shared import protocol

ROOT = Path(__file__).resolve().parent.parent
results: list[tuple[str, bool]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))


def check_pytest() -> None:
    p = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True
    )
    lines = p.stdout.strip().splitlines()
    record("1. pytest", p.returncode == 0, lines[-1] if lines else p.stderr[-200:])


def check_settings() -> None:
    s = load_settings()
    record(
        "2. settings and API key",
        bool(s.gemini_api_key),
        f"port {s.port}, model {s.model}"
        if s.gemini_api_key
        else "GEMINI_API_KEY is empty: check .env",
    )


async def check_echo() -> None:
    s = load_settings()
    server = subprocess.Popen(
        [sys.executable, "-m", "voice_agent.server.main"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        await asyncio.sleep(2)
        if server.poll() is not None:
            record("3. WebSocket echo", False, "server exited: is another server using the port?")
            return
        async with connect(f"ws://{s.host}:{s.port}") as ws:
            await ws.send(protocol.encode(protocol.START))
            ready = protocol.decode(await asyncio.wait_for(ws.recv(), 10))
            if ready["type"] != protocol.READY:
                detail = ready.get("message") or ready["type"]
                record("3. WebSocket echo", False, f"start failed ({ready['type']!r}): {detail}")
                return

            await ws.send(protocol.encode(protocol.TEXT, text="hello"))
            reply: dict = {}
            while True:
                raw = await asyncio.wait_for(ws.recv(), 15)
                if isinstance(raw, bytes):
                    continue
                msg = protocol.decode(raw)
                if msg["type"] in {protocol.TRANSCRIPT, protocol.ERROR}:
                    reply = msg
                    break
            await ws.send(protocol.encode(protocol.STOP))
        ok = reply.get("type") == protocol.TRANSCRIPT and bool(reply.get("text"))
        record("3. WebSocket echo", ok, f"got {ready['type']!r} then {reply.get('text')!r}")
    except Exception as exc:
        record("3. WebSocket echo", False, repr(exc))
    finally:
        server.terminate()


def check_audio_devices() -> None:
    try:
        sd.check_input_settings(samplerate=protocol.INPUT_SAMPLE_RATE, channels=1, dtype="int16")
        sd.check_output_settings(samplerate=protocol.OUTPUT_SAMPLE_RATE, channels=1, dtype="int16")
        record("4. audio devices", True, "default mic and speaker accept our formats")
    except Exception as exc:
        record("4. audio devices", False, str(exc))


def check_gemini() -> None:
    script = ROOT / "tests" / "manual_gemini.py"
    try:
        p = subprocess.run(
            [sys.executable, str(script)], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired:
        record("5. Gemini connection", False, "timed out after 60 seconds")
        return
    audio = 0
    for line in p.stdout.splitlines():
        if line.startswith("Audio bytes:"):
            audio = int(line.split(":")[1])
    if p.returncode == 0 and audio > 0:
        record("5. Gemini connection", True, p.stdout.strip().splitlines()[0])
    else:
        err = (p.stderr.strip().splitlines() or ["no audio received"])[-1]
        record("5. Gemini connection", False, err)


def main() -> None:
    check_pytest()
    check_settings()
    asyncio.run(check_echo())
    check_audio_devices()
    check_gemini()
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} passed")
    print("Still manual: python tests/manual_loopback.py (do you hear yourself?)")


if __name__ == "__main__":
    main()