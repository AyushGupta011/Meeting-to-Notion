"""Notion writer module re-export.

The implementation lives in src.memory.writer in this project snapshot.
This file exists so imports remain stable at src.notion.writer.
"""

from src.memory.writer import NotionWriterAgent, _try_parse_date

__all__ = ["NotionWriterAgent", "_try_parse_date"]
