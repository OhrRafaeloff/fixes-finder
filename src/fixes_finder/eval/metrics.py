"""Top-k accuracy: how often the right answer is among a method's first k guesses."""


def hit_at_k(predictions: list[str], targets: list[str], k: int) -> bool:
    """True if any of the first `k` predictions is one of the targets.

    predictions: guessed SHAs, best first, e.g. ["aaa", "bbb", "ccc"]
    targets:     correct SHAs (usually 1, sometimes 2), e.g. ["bbb"]
    """
    # Same as: for guess in predictions[:k]: if guess in targets: return True / return False
    return any(guess in targets for guess in predictions[:k])


def accuracy_at_k(results: list[tuple[list[str], list[str]]], k: int) -> float:
    """Fraction of cases that are a hit at k. `results` = [(predictions, targets), ...]."""
    if not results:
        return 0.0
    hits = sum(hit_at_k(preds, targets, k) for preds, targets in results)  # True counts as 1
    return hits / len(results)
