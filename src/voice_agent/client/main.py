import asyncio
import logging
import sys

from websockets.exceptions import WebSocketException

from voice_agent.client.connection import Connection
from voice_agent.config import load_settings, setup_logging
from voice_agent.shared import protocol

log = logging.getLogger(__name__)


async def receive_loop(conn: Connection) -> None:
    """Print messages received from the voice agent server."""
    async for raw in conn.messages():
        if isinstance(raw, bytes):
            continue
        try:
            msg = protocol.decode(raw)
        except protocol.ProtocolError as exc:
            log.warning("invalid server message: %s", exc)
            continue

        msg_type = msg["type"]
        if msg_type == protocol.READY:
            print("Server ready. Type a message and press Enter (type 'quit' to exit).", flush=True)
        elif msg_type == protocol.TRANSCRIPT:
            role = msg.get("role", "agent")
            text = msg.get("text", "")
            print(f"{role}: {text}", flush=True)
        elif msg_type == protocol.ERROR:
            print(f"error: {msg.get('message', '')}", file=sys.stderr, flush=True)
        else:
            log.debug("received event: %s", msg)


async def send_loop(conn: Connection) -> None:
    """Read lines from stdin and send them to the server."""
    while True:
        line = await asyncio.to_thread(sys.stdin.readline)
        if not line:
            break
        text = line.strip()
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            break
        await conn.send_event(protocol.TEXT, text=text)

    await conn.send_event(protocol.STOP)


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    url = f"ws://{settings.host}:{settings.port}"
    log.info("connecting to %s", url)

    async with Connection(url) as conn:
        await conn.send_event(protocol.START)
        receiver = asyncio.create_task(receive_loop(conn))
        try:
            await send_loop(conn)
            await asyncio.wait_for(receiver, timeout=2.0)
        except asyncio.TimeoutError:
            pass
        finally:
            if not receiver.done():
                receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except (OSError, WebSocketException) as exc:
        logging.getLogger(__name__).error("connection failed: %s", exc)
        sys.exit(1)
