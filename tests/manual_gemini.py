import asyncio

from google import genai
from google.genai import types

from voice_agent.config import load_settings
from voice_agent.server.providers.gemini_live import DEFAULT_SYSTEM_INSTRUCTION
from voice_agent.server.session import OUTBOUND_CALL_START_PROMPT


async def main() -> None:
    settings = load_settings()
    if not settings.gemini_api_key:
        raise SystemExit("GEMINI_API_KEY is missing from .env")

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1beta"},
    )
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction=DEFAULT_SYSTEM_INSTRUCTION,
    )

    audio_bytes = 0
    transcript = ""
    async with client.aio.live.connect(model=settings.model, config=config) as session:
        await session.send_realtime_input(text=OUTBOUND_CALL_START_PROMPT)
        async for response in session.receive():
            content = response.server_content
            if content is None:
                continue
            if content.model_turn:
                for part in content.model_turn.parts:
                    if part.inline_data:
                        audio_bytes += len(part.inline_data.data)
            if content.output_transcription:
                transcript += content.output_transcription.text
            if content.turn_complete:
                break

    print(f"Reply text : {transcript!r}")
    print(f"Audio bytes: {audio_bytes}")


if __name__ == "__main__":
    asyncio.run(main())