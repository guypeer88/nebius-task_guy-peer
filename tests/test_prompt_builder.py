from app.models import RepoFileSnippet, RepoSnapshot
from app.prompt_builder import PromptBuilder


def test_prompt_builder_contains_schema_and_context() -> None:
    snapshot = RepoSnapshot(
        owner="example",
        repo="demo",
        default_branch="main",
        description="Demo service",
        primary_language="Python",
        topics=["api", "demo"],
        stars=3,
        top_level_entries=["README.md", "src", "tests"],
        selected_paths=["README.md", "src/main.py"],
        files=[RepoFileSnippet(path="README.md", excerpt="# Demo", truncated=False)],
    )

    builder = PromptBuilder()
    messages = builder.build_messages(snapshot)

    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    body = messages[1]["content"]
    assert "example/demo" in body
    assert '"summary": "string"' in body
    assert '"structure": "string"' in body
    assert "Representative file excerpts" in body
    assert "README.md" in body
