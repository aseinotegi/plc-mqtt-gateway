"""Dominio etiquetas: qué variables se leen del PLC, cómo se decodifican y cuándo cambian."""

from .change import ChangeDetector
from .tags import ReadBlock, Tag, TagError, Value, plan_reads

__all__ = ["ChangeDetector", "ReadBlock", "Tag", "TagError", "Value", "plan_reads"]
