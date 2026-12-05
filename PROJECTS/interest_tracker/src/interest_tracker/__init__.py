"""A deterministic interest tracking domain for AI Workspace tests."""

from .models import InterestItem, Recommendation
from .service import InterestService

__all__ = ["InterestItem", "Recommendation", "InterestService"]
