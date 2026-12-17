"""Manual check: speak into the mic and hear yourself. Wear headphones!"""
import asyncio

from voice_agent.client.microphone import Microphone
from voice_agent.client.speaker import Speaker
from voice_agent.shared import protocol


async def main() -> None:
    mic = Microphone()
    speaker = Speaker(sample_rate=protocol.INPUT_SAMPLE_RATE)
    mic.start()
    speaker.start()
    print("Speak now. You should hear yourself. Ctrl+C to stop.")
    try:
        async for chunk in mic.chunks():
            speaker.play(chunk)
    finally:
        mic.stop()
        speaker.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass