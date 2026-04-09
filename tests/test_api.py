from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import RepoSnapshot, RepositoryValidationError, SummaryResponse, UpstreamAPIError


class FakeGitHubClient:
    async def fetch_repo_snapshot(self, _: str) -> RepoSnapshot:
        return RepoSnapshot(owner="owner", repo="repo", default_branch="main")


class FakeSummarizer:
    async def summarize(self, _: RepoSnapshot) -> SummaryResponse:
        return SummaryResponse(
            summary="Repository provides a concise API service.",
            technologies=["Python", "FastAPI"],
            structure="Application code in app/, tests in tests/.",
        )


class FailingGitHubClient:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    async def fetch_repo_snapshot(self, _: str) -> RepoSnapshot:
        raise self.exc


def test_summarize_endpoint_success() -> None:
    app = create_app(
        settings=Settings(nebius_api_key="test"),
        github_client=FakeGitHubClient(),
        summarizer=FakeSummarizer(),
    )
    client = TestClient(app)

    response = client.post("/summarize", json={"github_url": "https://github.com/owner/repo"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]
    assert payload["technologies"]
    assert payload["structure"]
    assert isinstance(payload["structure"], str)


def test_summarize_endpoint_invalid_payload() -> None:
    app = create_app(
        settings=Settings(nebius_api_key="test"),
        github_client=FakeGitHubClient(),
        summarizer=FakeSummarizer(),
    )
    client = TestClient(app)

    response = client.post("/summarize", json={"github_url": "not-a-url"})
    assert response.status_code == 422


def test_summarize_endpoint_repository_validation_error() -> None:
    app = create_app(
        settings=Settings(nebius_api_key="test"),
        github_client=FailingGitHubClient(RepositoryValidationError("bad repo")),
        summarizer=FakeSummarizer(),
    )
    client = TestClient(app)

    response = client.post("/summarize", json={"github_url": "https://github.com/owner/repo"})
    assert response.status_code == 400
    assert response.json()["status"] == "error"
    assert response.json()["message"] == "bad repo"


def test_summarize_endpoint_upstream_error() -> None:
    app = create_app(
        settings=Settings(nebius_api_key="test"),
        github_client=FailingGitHubClient(UpstreamAPIError("upstream down")),
        summarizer=FakeSummarizer(),
    )
    client = TestClient(app)

    response = client.post("/summarize", json={"github_url": "https://github.com/owner/repo"})
    assert response.status_code == 502
    assert response.json()["status"] == "error"
    assert response.json()["message"] == "upstream down"
