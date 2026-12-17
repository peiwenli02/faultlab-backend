"""当前登录用户的个人统计数据（首页数据概览）"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import User, TrainingSession, TrainingScoreDetail
from app.dependencies import get_current_user
from app.services.scoring_service import score_to_level

router = APIRouter()


@router.get("/stats")
def my_stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """按 current_user.id 统计训练次数 / 已完成案例 / 平均分 / 能力等级

    新用户无任何记录时返回 0 / 0 / 0 / 暂无。
    """
    user_sessions = db.query(TrainingSession).filter(TrainingSession.user_id == user.id)

    total_sessions = user_sessions.count()

    completed_cases = (
        db.query(func.count(func.distinct(TrainingSession.case_id)))
        .filter(
            TrainingSession.user_id == user.id,
            TrainingSession.phase == "completed",
        )
        .scalar()
        or 0
    )

    # 平均分：优先取会话已落库的 total_score
    totals: list[float] = [s.total_score for s in user_sessions.all() if s.total_score is not None]

    # 兜底：从训练评分明细按会话汇总（五维求和 = 该会话总分）
    if not totals:
        rows = (
            db.query(func.sum(TrainingScoreDetail.score))
            .join(TrainingSession, TrainingSession.id == TrainingScoreDetail.session_id)
            .filter(TrainingSession.user_id == user.id)
            .group_by(TrainingScoreDetail.session_id)
            .all()
        )
        totals = [r[0] for r in rows if r[0] is not None]

    if totals:
        avg_score = round(sum(totals) / len(totals), 1)
        level = score_to_level(avg_score)
    else:
        avg_score = 0.0
        level = "暂无"

    return {
        "total_sessions": total_sessions,
        "completed_cases": completed_cases,
        "avg_score": avg_score,
        "level": level,
    }
