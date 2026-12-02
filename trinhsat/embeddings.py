import json
import math


class BgeM3Embedder:
    def __init__(self, model_name: str = "BAAI/bge-m3"):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, batch_size=8, show_progress_bar=False).tolist()


def to_pgvector(v) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def parse_pgvector(s: str) -> list[float]:
    return [float(x) for x in json.loads(s)]


def cosine(a, b) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def article_text(title: str, body: str, max_chars: int = 2000) -> str:
    return f"{title}\n{body[:max_chars]}"
