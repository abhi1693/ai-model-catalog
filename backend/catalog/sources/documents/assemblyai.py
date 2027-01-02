"""AssemblyAI bills recorded audio, open sessions and synthesized text separately."""

from ...schemas.catalog import Offering
from ...schemas.pricing import Rate
from ..feeds import ProviderFeed
from ..listings import MILLION, listing
from .tables import tables, usd

PROVIDER = "assemblyai"
URL = "https://www.assemblyai.com/docs/getting-started/models"
SPEECH = "Text to Speech"
RECORDED = "Pre-recorded Speech to Text"
STREAMING = "Streaming Speech to Text"

# Exact speech_model and model IDs from the three API selection guides.
MODELS = {
    SPEECH: {
        "AssemblyAI-TTS-1": "assemblyai-tts-1",
        "AssemblyAI-TTS-1.1": "assemblyai-tts-1-1",
    },
    RECORDED: {
        "AssemblyAI-STT-3.7": "assemblyai-stt-3-7",
        "Universal-2": "universal-2",
    },
    STREAMING: {
        "AssemblyAI-STT-3.7-Realtime-Agent": "assemblyai-stt-3-7-realtime-agent",
        "AssemblyAI-STT-3.7-Realtime": "assemblyai-stt-3-7-realtime",
        "Universal-3.6 Pro Realtime": "universal-3-6-pro",
    },
}
COLUMNS = {
    SPEECH: "Price",
    RECORDED: "Price per Hour",
    STREAMING: "Price per Hour (session duration)",
}


def rate(section: str, cell: str) -> Rate:
    suffix = " per 1M input characters" if section == SPEECH else "/hr"
    if not cell.endswith(suffix):
        raise ValueError("Unexpected AssemblyAI billing unit")
    price = usd(cell.removesuffix(suffix))
    if section == SPEECH:
        return Rate(
            modality="text",
            direction="input",
            unit="character",
            quantity=MILLION,
            price=price,
        )
    live = section == STREAMING
    return Rate(
        modality="session" if live else "audio",
        direction="request" if live else "input",
        unit="hour",
        quantity=1,
        price=price,
    )


def parse(body: bytes) -> list[Offering]:
    pricing = body.decode().partition("## Pricing\n")[2].partition("\n## ")[0]
    sheets = list(tables(pricing))
    result = []
    for section, models in MODELS.items():
        ((_, header, rows),) = (sheet for sheet in sheets if sheet[0] == section)
        if header != ["Model", COLUMNS[section], "Volume discounts"]:
            raise ValueError("Unrecognized AssemblyAI pricing columns")
        if len(rows) != len(models) or {row[0] for row in rows} != models.keys():
            raise ValueError("Unexpected or missing AssemblyAI model")
        speech = section == SPEECH
        for label, cell, _ in rows:
            result.append(
                listing(
                    PROVIDER,
                    "AssemblyAI",
                    URL,
                    models[label],
                    [rate(section, cell)],
                    name=label,
                    kind="speech" if speech else "transcription",
                    inputs=["text" if speech else "audio"],
                    outputs=["audio" if speech else "text"],
                )
            )
    return result


feed = ProviderFeed(
    PROVIDER,
    "AssemblyAI speech pricing",
    URL,
    parse,
    document_url=URL + ".md",
    pricing_only=True,
    allow_directory_prices=False,
)
