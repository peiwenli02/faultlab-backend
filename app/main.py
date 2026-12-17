"""FastAPI 入口"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import models as M  # noqa: F401 确保模型注册
from app.db.base import Base, engine
from app.db.models import init_db

from app.api.auth import router as auth_router
from app.api.cases import router as cases_router
from app.api.sessions import router as sessions_router
from app.api.simulation import router as sim_router
from app.api.evidence import router as evidence_router
from app.api.reasoning import router as reasoning_router
from app.api.repair import router as repair_router
from app.api.ai import router as ai_router
from app.api.report import router as report_router
from app.api.teacher import router as teacher_router
from app.api.me import router as me_router

app = FastAPI(title="FaultLab Backend", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://37qbbnzytpsl5astnfe.traesite.cn",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(cases_router, prefix="/api/cases", tags=["cases"])
app.include_router(sessions_router, prefix="/api/sessions", tags=["sessions"])
app.include_router(sim_router, prefix="/api/sim", tags=["sim"])
app.include_router(evidence_router, prefix="/api/evidence", tags=["evidence"])
app.include_router(reasoning_router, prefix="/api/reasoning", tags=["reasoning"])
app.include_router(repair_router, prefix="/api/repair", tags=["repair"])
app.include_router(ai_router, prefix="/api/ai", tags=["ai"])
app.include_router(report_router, prefix="/api/reports", tags=["reports"])
app.include_router(teacher_router, prefix="/api/teacher", tags=["teacher"])
app.include_router(me_router, prefix="/api/me", tags=["me"])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
