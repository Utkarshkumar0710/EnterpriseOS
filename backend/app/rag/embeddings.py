"""Embedding provider interface, deterministic offline embedder, and optional MiniLM."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from app.core.config import Settings

DEFAULT_EMBEDDING_DIMENSION = 384
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingUnavailableError(RuntimeError):
    """Raised when an optional local embedding runtime/model is unavailable."""


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Provider-independent interface for generating fixed-dimension embeddings."""

    @property
    def model_name(self) -> str:
        """Identifier of the embedding model or algorithm."""
        ...

    @property
    def dimension(self) -> int:
        """Output vector dimensionality."""
        ...

    def embed_text(self, text: str) -> list[float]:
        """Generate a normalized embedding vector for a single string."""
        ...

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate normalized embedding vectors for a batch of strings."""
        ...


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0.0:
        fallback = [0.0] * len(vec)
        if fallback:
            fallback[0] = 1.0
        return fallback
    return [v / norm for v in vec]


class DeterministicOfflineEmbedder:
    """Deterministic, zero-network 384-dim feature-hashing embedder.

    Note: Deterministic hash embeddings provide reproducible lexical overlap
    signals for offline development and automated testing. They do NOT provide
    production-grade neural semantic understanding.
    """

    def __init__(
        self,
        *,
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        model_name: str = "deterministic-blake2b-384v1",
    ) -> None:
        if dimension <= 0:
            raise ValueError("Embedding dimension must be positive.")
        self._dimension = dimension
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        """Return deterministic embedder identifier."""
        return self._model_name

    @property
    def dimension(self) -> int:
        """Return fixed vector dimensionality (384 by default)."""
        return self._dimension

    def _project_feature(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        raw = int.from_bytes(digest, "little", signed=False)
        bucket = raw % self._dimension
        sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    def embed_text(self, text: str) -> list[float]:
        """Embed text deterministically into a unit-normalized vector."""
        vec = [0.0] * self._dimension
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return _l2_normalize(vec)

        for idx, tok in enumerate(tokens):
            self._project_feature(vec, f"u:{tok}", 1.0)
            if idx + 1 < len(tokens):
                self._project_feature(vec, f"b:{tok}_{tokens[idx + 1]}", 0.7)
            if len(tok) >= 3:
                for pos in range(len(tok) - 2):
                    self._project_feature(vec, f"c:{tok[pos : pos + 3]}", 0.25)

        return _l2_normalize(vec)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a sequence of texts deterministically."""
        return [self.embed_text(item) for item in texts]


class SentenceTransformerEmbedder:
    """Optional lazy-loaded local SentenceTransformer adapter (no automatic downloads)."""

    def __init__(
        self,
        *,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._model: object | None = None

    @property
    def model_name(self) -> str:
        """Return configured SentenceTransformer model name."""
        return self._model_name

    @property
    def dimension(self) -> int:
        """Return expected vector dimensionality."""
        return self._dimension

    def _load_model(self) -> object:
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
        except ImportError as exc:
            raise EmbeddingUnavailableError(
                "sentence-transformers is not installed in this environment."
            ) from exc
        try:
            self._model = SentenceTransformer(self._model_name, local_files_only=True)
        except Exception as exc:
            raise EmbeddingUnavailableError(
                "Local embedding model weights are unavailable offline."
            ) from exc
        return self._model

    def embed_text(self, text: str) -> list[float]:
        """Embed a single text using the locally cached SentenceTransformer model."""
        return self.embed_texts([text])[0]

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts using the locally cached SentenceTransformer model."""
        if not texts:
            return []
        model = self._load_model()
        encode_fn = getattr(model, "encode", None)
        if encode_fn is None:
            raise EmbeddingUnavailableError("Loaded embedding model lacks an encode method.")
        raw = encode_fn(list(texts), normalize_embeddings=True)
        vectors: list[list[float]] = []
        for row in raw:
            values = [float(x) for x in row]
            if len(values) != self._dimension:
                raise EmbeddingUnavailableError(
                    f"Expected {self._dimension}-dim embedding, got {len(values)}."
                )
            vectors.append(_l2_normalize(values))
        return vectors


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Resolve the configured embedding provider without triggering model downloads."""
    provider = settings.embedding_provider.strip().lower()
    if provider in {"local", "deterministic", "mock", "offline"}:
        return DeterministicOfflineEmbedder(dimension=settings.embedding_dimension)
    if provider == "sentence_transformers":
        return SentenceTransformerEmbedder(
            model_name=settings.embedding_model,
            dimension=settings.embedding_dimension,
        )
    raise ValueError(f"Unsupported embedding_provider: {settings.embedding_provider}")
