from app.fallback import FallbackSummarizer
from app.models import RepoSnapshot


def test_fallback_structure_prefers_core_code_paths_over_docs_and_examples() -> None:
    snapshot = RepoSnapshot(
        owner="owner",
        repo="repo",
        default_branch="main",
        top_level_entries=["src", "docs", "README.md"],
        selected_paths=[
            "examples/server/README.md",
            "docs/README.md",
            "README.md",
            "package-lock.json",
            "src/main.py",
            "core/bootstrap.ts",
        ],
    )

    summarizer = FallbackSummarizer()
    result = summarizer.summarize(snapshot)

    assert "Representative files reviewed:" in result.structure
    representative = result.structure.split("Representative files reviewed:", maxsplit=1)[1]
    assert representative.index("core/bootstrap.ts") < representative.index("docs/README.md")
    assert representative.index("src/main.py") < representative.index("README.md")


def test_fallback_avoids_single_occurrence_extension_noise() -> None:
    snapshot = RepoSnapshot(
        owner="sample",
        repo="repo",
        default_branch="main",
        inferred_technologies=["TypeScript", "Node.js"],
        selected_paths=[
            "package.json",
            "src/main.ts",
            "src/router.ts",
            "src/client.ts",
            "scripts/one_off.rb",
        ],
    )

    response = FallbackSummarizer().summarize(snapshot)

    assert "TypeScript" in response.technologies
    assert "Ruby" not in response.technologies
