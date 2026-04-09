from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl


class SummaryRequest(BaseModel):
    github_url: HttpUrl


class SummaryResponse(BaseModel):
    summary: str = Field(min_length=1)
    technologies: list[str] = Field(min_length=1)
    structure: str = Field(min_length=1)


class RepoFileSnippet(BaseModel):
    path: str
    excerpt: str
    truncated: bool = False


class RepoSnapshot(BaseModel):
    owner: str
    repo: str
    default_branch: str
    description: str = ""
    primary_language: str | None = None
    topics: list[str] = Field(default_factory=list)
    stars: int = 0
    top_level_entries: list[str] = Field(default_factory=list)
    selected_paths: list[str] = Field(default_factory=list)
    files: list[RepoFileSnippet] = Field(default_factory=list)
    tree_truncated: bool = False
    partial_content: bool = False
    inferred_technologies: list[str] = Field(default_factory=list)


class RepositoryValidationError(Exception):
    pass


class UpstreamAPIError(Exception):
    pass
