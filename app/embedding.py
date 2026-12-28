
import os
from pathlib import Path
from mimetypes import guess_type

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

MODEL_NAME = "gemini-embedding-2"
EMBEDDING_DIMENSION = 3072

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)


def generate_image_embedding(image_path: str) -> list[float]:
    path = Path(image_path)

    if not path.exists():
        raise FileNotFoundError(f"Image not found: {path}")

    mime_type, _ = guess_type(path)

    if mime_type not in ("image/jpeg", "image/png", "image/webp"):
        raise ValueError(f"Unsupported image format: {mime_type}")

    image_bytes = path.read_bytes()

    response = client.models.embed_content(
        model=MODEL_NAME,
        contents=[
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type,
            )
        ],
        config=types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIMENSION
        ),
    )

    embedding = response.embeddings[0].values

    if len(embedding) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSION} dimensions, "
            f"got {len(embedding)}"
        )

    return embedding
