import numpy as np

from personal_rag.embeddings import HashingEmbedder


def test_hashing_embedder_is_deterministic_and_normalized() -> None:
    embedder = HashingEmbedder(dimension=256)
    first, second = embedder.encode(["Python 函数参数", "Python 函数参数"])
    assert np.allclose(first, second)
    assert np.isclose(np.linalg.norm(first), 1.0)


def test_hashing_embedder_prefers_shared_terms() -> None:
    embedder = HashingEmbedder(dimension=512)
    query, relevant, unrelated = embedder.encode(
        ["Python 函数参数", "Python 函数可以接收位置参数和关键字参数", "今天天气适合散步"]
    )
    assert float(query @ relevant) > float(query @ unrelated)
