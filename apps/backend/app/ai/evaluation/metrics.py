def recall_at_k(expected: set[str], ranked: list[str], k: int) -> float:
    if not expected:
        return 0.0
    return len(expected.intersection(ranked[:k])) / len(expected)


def hit_at_k(expected: set[str], ranked: list[str], k: int) -> float:
    """1.0, если хотя бы один релевантный элемент попал в топ-k, иначе 0.0."""
    if not expected:
        return 0.0
    return 1.0 if expected.intersection(ranked[:k]) else 0.0


def reciprocal_rank(expected: set[str], ranked: list[str]) -> float:
    for index, item in enumerate(ranked, start=1):
        if item in expected:
            return 1 / index
    return 0.0
