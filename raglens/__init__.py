"""RAGLens. Diagnose the evidence path without running the model."""

from .capture import trace
from .core import analyze, read_jsonl
from .diagnostics import diagnose
from .framework import RAGLens
from .report import render_html
from .sdk import Collector, chunk_id, init, observe, stage

__all__ = [
    "RAGLens",
    "analyze",
    "read_jsonl",
    "render_html",
    "trace",
    "diagnose",
    "init",
    "Collector",
    "observe",
    "stage",
    "chunk_id",
]
__version__ = "0.3.0"
