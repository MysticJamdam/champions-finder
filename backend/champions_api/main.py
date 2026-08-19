from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers import meta, pokemon, teams

app = FastAPI(
    title="Champions Team Finder API",
    description=(
        "Reverse-search for published Pokemon Champions teams. "
        "Given 2-3 Pokemon seen at team preview, find known teams containing all of them."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(pokemon.router)
app.include_router(teams.router)
app.include_router(meta.router)


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "active_format": settings.active_format}
