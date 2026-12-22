import os
import numpy as np
from typing import List, Optional
from sentence_transformers import SentenceTransformer


class MedicalEmbeddingEncoder:
    """Wrapper around a SentenceTransformer encoder for text embeddings."""

    def __init__(self, model_name: Optional[str] = None, device: Optional[str] = None):
        self.model_name = model_name or os.environ.get(
            "MEDICAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2"
        )
        self.device = device
        self.model = SentenceTransformer(self.model_name, device=device)

    def encode_texts(self, texts: List[str], batch_size: int = 64, normalize: bool = True) -> np.ndarray:
        """Encode a list of texts into embeddings."""
        if not texts:
            return np.empty((0, self.model.get_sentence_embedding_dimension()), dtype=np.float32)
        embeddings = self.model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=True,
            normalize_embeddings=normalize,
        ).astype(np.float32)
        
        return embeddings

    def encode_query(self, text: str) -> np.ndarray:
        """Encode a single query text into an embedding."""
        embedding = self.model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
        return np.asarray(embedding, dtype=np.float32)
