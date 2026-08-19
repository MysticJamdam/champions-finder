"""Serverless entrypoint.

Vercel serves everything under /api/* from this file and everything else from
the built frontend, so the app runs on one origin and needs no CORS at all.

The API is read-only, which is what makes it deployable this way: ingestion
stays a local batch job against the same database and is never part of the
deployed surface.
"""

from champions_api.main import app

# Vercel's Python runtime looks for a module-level ASGI app named `app`.
__all__ = ["app"]
