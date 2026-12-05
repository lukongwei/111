"""Human-readable and machine-readable summaries."""

from __future__ import annotations

from collections import Counter

from .models import InterestItem, Recommendation
from .parser import extract_keywords
from .metrics import InterestMetrics, calculate_metrics


def tag_counts(items: list[InterestItem]) -> dict[str, int]:
    return dict(Counter(tag for item in items for tag in item.tags).most_common())


def build_report(items: list[InterestItem], recommendations: list[Recommendation]) -> dict[str, object]:
    texts = " ".join(f"{item.title} {item.text}" for item in items)
    return {
        "total_items": len(items),
        "completed_items": sum(item.completed for item in items),
        "total_views": sum(item.views for item in items),
        "tag_counts": tag_counts(items),
        "keywords": list(extract_keywords(texts)),
        "recommendations": [item.to_dict() for item in recommendations],
    }


def format_report(report: dict[str, object]) -> str:
    lines = [
        f"Items: {report['total_items']}",
        f"Completed: {report['completed_items']}",
        f"Views: {report['total_views']}",
        f"Tags: {report['tag_counts']}",
        f"Keywords: {', '.join(report['keywords'])}",
    ]
    if report["recommendations"]:
        lines.append("Recommendations:")
        lines.extend(f"- {item['title']} ({item['score']:.2f})" for item in report["recommendations"])
    return "\n".join(lines)


def report_by_source(items: list[InterestItem]) -> dict[str, dict[str, object]]:
    groups: dict[str, list[InterestItem]] = {}
    for item in items:
        groups.setdefault(item.source, []).append(item)
    return {source: calculate_metrics(group).as_dict() for source, group in sorted(groups.items())}


def report_by_tag(items: list[InterestItem]) -> dict[str, dict[str, object]]:
    groups: dict[str, list[InterestItem]] = {}
    for item in items:
        for tag in item.tags:
            groups.setdefault(tag, []).append(item)
    return {tag: calculate_metrics(group).as_dict() for tag, group in sorted(groups.items())}


def report_quality(items: list[InterestItem]) -> dict[str, object]:
    metrics: InterestMetrics = calculate_metrics(items)
    return {
        "has_items": bool(items),
        "tagged_ratio": metrics.tagged_ratio,
        "source_count": metrics.source_count,
        "completion_rate": metrics.completed / metrics.total if metrics.total else 0.0,
        "ready_for_retrieval": bool(items) and metrics.tagged_ratio >= 0.5,
    }


def report_markdown(report: dict[str, object]) -> str:
    """Render a compact report for humans while JSON remains the source format."""

    lines = ["# Interest Tracker Report", "", f"- Items: {report['total_items']}",
             f"- Completed: {report['completed_items']}", f"- Views: {report['total_views']}"]
    if report.get("tag_counts"):
        lines.extend(["", "## Tags", ""])
        lines.extend(f"- {tag}: {count}" for tag, count in report["tag_counts"].items())
    return "\n".join(lines)


def report_event_quality(items: list[InterestItem], events: list[object]) -> dict[str, object]:
    """Summarize whether stored interaction history is useful for experiments."""

    item_ids = {item.item_id for item in items}
    event_ids = {getattr(event, "item_id", None) for event in events}
    linked = len(item_ids & event_ids)
    return {
        "items": len(items),
        "events": len(events),
        "linked_items": linked,
        "coverage": linked / len(item_ids) if item_ids else 0.0,
        "ready": bool(items) and linked > 0,
    }


def report_recommendation_spread(recommendations: list[Recommendation]) -> dict[str, float | int]:
    scores = [recommendation.score for recommendation in recommendations]
    return {
        "count": len(scores),
        "highest": max(scores, default=0.0),
        "lowest": min(scores, default=0.0),
        "spread": max(scores, default=0.0) - min(scores, default=0.0),
    }


def report_tag_pairs(items: list[InterestItem]) -> dict[str, int]:
    pairs: Counter[str] = Counter()
    for item in items:
        tags = sorted(set(item.tags))
        for index, first in enumerate(tags):
            for second in tags[index + 1:]:
                pairs[f"{first}+{second}"] += 1
    return dict(pairs.most_common())


def report_title_lengths(items: list[InterestItem]) -> dict[str, float | int]:
    lengths = [len(item.title) for item in items]
    return {
        "minimum": min(lengths, default=0),
        "maximum": max(lengths, default=0),
        "average": round(sum(lengths) / len(lengths), 3) if lengths else 0.0,
        "long_titles": sum(length > 60 for length in lengths),
    }


def report_text_lengths(items: list[InterestItem]) -> dict[str, float | int]:
    lengths = [len(item.text) for item in items]
    return {
        "minimum": min(lengths, default=0),
        "maximum": max(lengths, default=0),
        "average": round(sum(lengths) / len(lengths), 3) if lengths else 0.0,
        "empty_texts": sum(length == 0 for length in lengths),
    }


def report_source_balance(items: list[InterestItem]) -> dict[str, float]:
    counts = Counter(item.source for item in items)
    total = len(items)
    return {source: round(count / total, 4) for source, count in sorted(counts.items())} if total else {}


def report_completion_by_tag(items: list[InterestItem]) -> dict[str, float]:
    grouped: dict[str, list[InterestItem]] = {}
    for item in items:
        for tag in item.tags:
            grouped.setdefault(tag, []).append(item)
    return {tag: round(sum(item.completed for item in group) / len(group), 4)
            for tag, group in sorted(grouped.items())}


def report_view_histogram(items: list[InterestItem]) -> dict[str, int]:
    buckets = {"zero": 0, "one_to_two": 0, "three_to_five": 0, "six_plus": 0}
    for item in items:
        if item.views == 0:
            buckets["zero"] += 1
        elif item.views <= 2:
            buckets["one_to_two"] += 1
        elif item.views <= 5:
            buckets["three_to_five"] += 1
        else:
            buckets["six_plus"] += 1
    return buckets


def report_retrieval_readiness(items: list[InterestItem]) -> dict[str, object]:
    quality = report_quality(items)
    title_lengths = report_title_lengths(items)
    text_lengths = report_text_lengths(items)
    warnings: list[str] = []
    if not quality["has_items"]:
        warnings.append("dataset is empty")
    if float(quality["tagged_ratio"]) < 0.5:
        warnings.append("too few tagged items")
    if int(text_lengths["empty_texts"]) > 0:
        warnings.append("some items have empty text")
    if int(title_lengths["long_titles"]) > 0:
        warnings.append("some titles may be noisy retrieval labels")
    return {"ready": not warnings, "warnings": warnings, "quality": quality,
            "title_lengths": title_lengths, "text_lengths": text_lengths}


def report_ranked_titles(recommendations: list[Recommendation]) -> list[dict[str, object]]:
    return [{"rank": index, "title": item.title, "score": round(item.score, 4),
             "confidence": "high" if item.is_high_confidence() else "normal"}
            for index, item in enumerate(recommendations, start=1)]


def report_recommendation_reasons(recommendations: list[Recommendation]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for recommendation in recommendations:
        for reason in recommendation.reasons:
            counts[reason.split("=", 1)[0]] += 1
    return dict(counts.most_common())
