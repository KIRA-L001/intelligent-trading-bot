"""Core foundation services: configuration, logging, DI context and registries.

These modules are intentionally dependency-light (standard library + pydantic
only). They must NOT import from the legacy ``common`` package, because that
package pulls in the full native ML/TA stack (ta-lib, tensorflow, ...) at import
time. Keeping the core light means it stays importable and unit-testable in a
minimal environment.
"""
