"""Simple lexical similarity used to exercise relation expansion.

This module intentionally stays deterministic. It gives the Workspace a useful
secondary graph: one interest can lead to another through shared tags and
shared content words. The result is an explanation, not a learned embedding.
"""

from __future__ import annotations

from .models import InterestItem, SimilarityMatch
from .parser import extract_keywords
from .utils import clamp, split_words


STOP_WORDS = frozenset({
    "about", "after", "again", "also", "from", "into", "that", "their",
    "there", "these", "this", "with", "your", "have", "will", "what",
})


def content_words(item: InterestItem) -> set[str]:
    return {word for word in split_words(item.searchable_text()) if word not in STOP_WORDS and len(word) > 2}


def shared_features(first: InterestItem, second: InterestItem) -> tuple[set[str], set[str]]:
    tags = {tag.casefold() for tag in first.tags} & {tag.casefold() for tag in second.tags}
    words = content_words(first) & content_words(second)
    return tags, words


def similarity_score(first: InterestItem, second: InterestItem) -> float:
    tags, words = shared_features(first, second)
    tag_score = len(tags) / max(1, len(set(first.tags) | set(second.tags)))
    word_score = len(words) / max(1, len(content_words(first) | content_words(second)))
    return clamp(tag_score * 0.6 + word_score * 0.4)


def compare_items(first: InterestItem, second: InterestItem) -> SimilarityMatch:
    tags, words = shared_features(first, second)
    return SimilarityMatch(first.item_id, second.item_id, similarity_score(first, second),
                           tuple(sorted(tags)), tuple(sorted(words)))


def nearest_neighbors(item: InterestItem, candidates: list[InterestItem], limit: int = 5) -> list[SimilarityMatch]:
    matches = [compare_items(item, candidate) for candidate in candidates if candidate.item_id != item.item_id]
    matches = [match for match in matches if match.score > 0]
    return sorted(matches, key=lambda match: (-match.score, match.related_id))[:limit]


def similarity_explanation(match: SimilarityMatch) -> str:
    features = list(match.shared_tags) + list(match.shared_words)
    return f"{match.item_id} relates to {match.related_id}: {match.score:.2f} via {', '.join(features)}"


def keyword_overlap(first: InterestItem, second: InterestItem) -> tuple[str, ...]:
    return tuple(sorted(set(extract_keywords(first.text)) & set(extract_keywords(second.text))))
