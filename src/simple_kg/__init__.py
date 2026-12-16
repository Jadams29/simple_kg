# src/simple_kg/__init__.py
"""simple_kg: extract document-to-document references from PDFs into a SQLite graph."""

from importlib.metadata import version

from simple_kg.api import KnowledgeGraph
from simple_kg.models import DocumentDetails, Reference, ReferencedIn

__version__ = version("simple-kg")

__all__ = ["DocumentDetails", "KnowledgeGraph", "Reference", "ReferencedIn", "__version__"]
