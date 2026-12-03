"""Backwards-compatible entry point. `uvicorn main:app` still works.

The real app lives in backend.main. Root index.html and quant.db are preserved.
"""

from backend.main import app

__all__ = ["app"]
