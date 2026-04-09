from __future__ import annotations

from fastapi import APIRouter, Request

from app.models import SummaryRequest, SummaryResponse

router = APIRouter()


@router.post("/summarize", response_model=SummaryResponse)
async def summarize(payload: SummaryRequest, request: Request) -> SummaryResponse:
    snapshot = await request.app.state.github_client.fetch_repo_snapshot(str(payload.github_url))
    return await request.app.state.summarizer.summarize(snapshot)
