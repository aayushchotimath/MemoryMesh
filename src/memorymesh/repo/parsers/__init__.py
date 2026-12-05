"""Default parser registry for MemoryMesh Repository Intelligence."""

from __future__ import annotations

from .base import ParserRegistry
from .go_parser import GoParser
from .java_parser import JavaParser
from .jsts_parser import JsTsParser
from .python_parser import PythonASTParser


def default_registry() -> ParserRegistry:
    registry = ParserRegistry()
    registry.register(PythonASTParser())
    registry.register(JsTsParser())
    registry.register(GoParser())
    registry.register(JavaParser())
    return registry
