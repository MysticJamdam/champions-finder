from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Format, Source
from ..schemas import FormatOut, SourceOut

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/formats", response_model=list[FormatOut])
def list_formats(db: Session = Depends(get_db)) -> list[FormatOut]:
    rows = db.execute(select(Format).order_by(Format.starts_on.desc().nullslast())).scalars()
    return [FormatOut.model_validate(f) for f in rows]


@router.get("/sources", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db)) -> list[SourceOut]:
    rows = db.execute(select(Source).order_by(Source.name)).scalars()
    return [SourceOut.model_validate(s) for s in rows]
