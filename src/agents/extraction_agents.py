"""Backward-compatible exports for legacy module path.

Tests and older imports refer to `src.agents.extraction_agents`.
The implementation now lives in `src.agents.extraction_agent`.
"""

from src.agents.extraction_agent import (
    decision_agent,
    formatter_agent,
    summarization_agent,
    task_extraction_agent,
)

__all__ = [
    "summarization_agent",
    "task_extraction_agent",
    "decision_agent",
    "formatter_agent",
]
