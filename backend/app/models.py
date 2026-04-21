from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, Uuid, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TraceModel(Base):
    __tablename__ = "traces"

    trace_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    model: Mapped[str] = mapped_column(String(255), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    eval_results: Mapped[list["EvalResultModel"]] = relationship(
        back_populates="trace",
        cascade="all, delete-orphan",
        order_by="EvalResultModel.created_at.desc()",
    )


class EvalRunModel(Base):
    __tablename__ = "eval_runs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255))
    criteria: Mapped[str] = mapped_column(Text)
    trace_ids: Mapped[list[str]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(64), default="pending", index=True)
    judge_model: Mapped[str] = mapped_column(String(255))
    avg_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["EvalResultModel"]] = relationship(
        back_populates="eval_run",
        cascade="all, delete-orphan",
        order_by="EvalResultModel.created_at.asc()",
    )


class EvalResultModel(Base):
    __tablename__ = "eval_results"
    __table_args__ = (UniqueConstraint("eval_run_id", "trace_id", name="uq_eval_results_run_trace"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    eval_run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("eval_runs.id", ondelete="CASCADE"), index=True)
    trace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("traces.trace_id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float)
    reasoning: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    eval_run: Mapped[EvalRunModel] = relationship(back_populates="results")
    trace: Mapped[TraceModel] = relationship(back_populates="eval_results")
