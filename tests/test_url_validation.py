import pytest

from app.github_client import parse_github_repository
from app.models import RepositoryValidationError


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://github.com/owner/repo", ("owner", "repo")),
        ("https://github.com/owner/repo/", ("owner", "repo")),
        ("https://github.com/owner/repo.git", ("owner", "repo")),
        ("http://github.com/Owner_1/repo-2", ("Owner_1", "repo-2")),
        ("https://www.github.com/foo/bar", ("foo", "bar")),
    ],
)
def test_parse_github_repository_valid(url: str, expected: tuple[str, str]) -> None:
    assert parse_github_repository(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/owner/repo",
        "https://github.com/owner",
        "ftp://github.com/owner/repo",
        "https://github.com/owner/repo/extra/path",
        "https://github.com/owner/in valid",
    ],
)
def test_parse_github_repository_invalid(url: str) -> None:
    with pytest.raises(RepositoryValidationError):
        parse_github_repository(url)
