from typing import Any, List

from openai import OpenAI


def create_openai_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key)


def normalize_embedding(raw_embedding: Any, expected_dim: int) -> List[float]:
    if isinstance(raw_embedding, list):
        embedding = raw_embedding
    elif hasattr(raw_embedding, "__iter__") and not isinstance(raw_embedding, (str, bytes)):
        embedding = list(raw_embedding)
    else:
        raise ValueError("Unexpected embedding type returned by OpenAI")

    if len(embedding) != expected_dim:
        raise ValueError(f"Embedding dimension mismatch: expected {expected_dim}, got {len(embedding)}")

    return embedding


def embed_text(client: OpenAI, model: str, text: str, expected_dim: int) -> List[float]:
    response = client.embeddings.create(model=model, input=text)
    raw_embedding = response.data[0].embedding
    return normalize_embedding(raw_embedding, expected_dim)
