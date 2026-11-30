"""Local embedding model for the vector arm.

DeepSeek's model list and pricing pages do not document an embedding API.
The pre-experiment vector arm uses BAAI/bge-small-zh-v1.5 on CPU.
Embedding quality is an appendix fact. It is not a structure result.
"""

from __future__ import annotations

EMBEDDER_NAME = "BAAI/bge-small-zh-v1.5"
EMBEDDER_DIM = 512
EMBEDDER_PARAMETERS = 23954432
EMBEDDER_MAX_POSITION_EMBEDDINGS = 512
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
EMBEDDER_LICENSE = "mit"


class EmbedderUnavailable(RuntimeError):
    pass


def load_embedder(loader=None):
    """Return ``text -> list[float]`` of length ``EMBEDDER_DIM``.

    ``loader`` is the sentence-transformers constructor, injectable in tests.
    A missing runtime raises ``EmbedderUnavailable`` and does not select
    ``stub-hash-v0``.
    """
    if loader is None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbedderUnavailable(
                "sentence-transformers is not installed, so "
                f"{EMBEDDER_NAME} cannot run. Refusing to fall back to stub-hash-v0."
            ) from exc
        loader = SentenceTransformer
    model = loader(EMBEDDER_NAME, device="cpu")

    def embed(text: str) -> list[float]:
        array = model.encode(
            [text],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        vector = [float(value) for value in array[0]]
        if len(vector) != EMBEDDER_DIM:
            raise EmbedderUnavailable(
                f"{EMBEDDER_NAME} returned dimension {len(vector)}, expected {EMBEDDER_DIM}"
            )
        return vector

    return embed
