from app.models import RepoSnapshot, SummaryResponse
from app.sanitizer import OutputSanitizer


def test_sanitizer_enforces_limits_and_deduplication() -> None:
    sanitizer = OutputSanitizer()

    noisy = "x" * 700
    response = SummaryResponse(
        summary=noisy,
        technologies=["  Python   ", "python", noisy],
        structure=f"python; src and tests; {noisy}",
    )
    snapshot = RepoSnapshot(owner="a", repo="b", default_branch="main", top_level_entries=["src", "tests"])

    cleaned = sanitizer.normalize(response, snapshot)

    assert len(cleaned.summary) <= 500
    assert len(cleaned.technologies) >= 1
    assert len(cleaned.structure) >= 1
    assert all(len(item) <= 500 for item in cleaned.technologies)
    assert len(cleaned.structure) <= 500
    assert len({item.lower() for item in cleaned.technologies}) == len(cleaned.technologies)


def test_sanitizer_fills_empty_fields_from_snapshot() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary=" ",
        technologies=[" "],
        structure=" ",
    )
    snapshot = RepoSnapshot(
        owner="owner",
        repo="repo",
        default_branch="main",
        inferred_technologies=["Python", "FastAPI"],
        top_level_entries=["app", "tests"],
    )

    cleaned = sanitizer.normalize(response, snapshot)

    assert cleaned.summary
    assert cleaned.technologies
    assert cleaned.structure


def test_sanitizer_normalizes_yaml_technology_variants() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["YAML-based configuration", "YAML configuration", "yaml"],
        structure="src directory",
    )

    cleaned = sanitizer.normalize(response)

    assert cleaned.technologies == ["YAML"]


def test_sanitizer_drops_non_core_when_core_runtime_exists() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["Python", "YAML", "Docker", "Terraform"],
        structure="src directory",
    )

    cleaned = sanitizer.normalize(response)

    assert cleaned.technologies == ["Python"]


def test_sanitizer_filters_weak_llm_technologies_using_snapshot_evidence() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["TypeScript", "Node.js", "Ruby"],
        structure="src layout",
    )
    snapshot = RepoSnapshot(
        owner="x",
        repo="y",
        default_branch="main",
        primary_language="TypeScript",
        inferred_technologies=["TypeScript", "Node.js"],
        selected_paths=[
            "package.json",
            "src/main.ts",
            "src/router.ts",
            "src/index.ts",
            "scripts/bootstrap.ts",
        ],
    )

    cleaned = sanitizer.normalize(response, snapshot)

    assert "TypeScript" in cleaned.technologies
    assert "Node.js" in cleaned.technologies
    assert "Ruby" not in cleaned.technologies


def test_sanitizer_enriches_single_technology_with_snapshot_evidence() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["TypeScript"],
        structure="Monorepo contains sdks and apps.",
    )
    snapshot = RepoSnapshot(
        owner="x",
        repo="y",
        default_branch="main",
        inferred_technologies=["TypeScript", "Node.js", "Python"],
        primary_language="TypeScript",
        selected_paths=["package.json", "src/index.ts", "sdks/python/server/core.py"],
    )

    cleaned = sanitizer.normalize(response, snapshot)

    assert "TypeScript" in cleaned.technologies
    assert "Node.js" in cleaned.technologies


def test_sanitizer_filters_docs_and_examples_from_structure_when_core_exists() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["Python"],
        structure=(
            "docs/architecture.md - high-level docs; "
            "examples/demo/app.py - demo app; "
            "src/api/router.py - core API router"
        ),
    )
    snapshot = RepoSnapshot(
        owner="x",
        repo="y",
        default_branch="main",
        selected_paths=["src/api/router.py", "src/api/server.py", "docs/architecture.md"],
    )

    cleaned = sanitizer.normalize(response, snapshot)

    assert "src/api/router.py" in cleaned.structure
    assert "docs/" not in cleaned.structure.lower()
    assert "examples/" not in cleaned.structure.lower()


def test_sanitizer_rebuilds_summary_when_disallowed_tech_is_mentioned() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="This repo uses TypeScript, Python, and Ruby for SDK implementations.",
        technologies=["TypeScript", "Python"],
        structure="src/core/main.ts",
    )
    snapshot = RepoSnapshot(
        owner="mcp",
        repo="ui",
        default_branch="main",
        description="UI over MCP",
        top_level_entries=["sdks", "docs", "package.json"],
        selected_paths=["sdks/typescript/client/src/index.ts", "sdks/python/server/src/core.py"],
        inferred_technologies=["TypeScript", "Python"],
    )

    cleaned = sanitizer.normalize(response, snapshot)

    assert "Ruby" not in cleaned.summary
    assert "TypeScript" in cleaned.summary


def test_sanitizer_makes_path_only_structure_descriptive() -> None:
    sanitizer = OutputSanitizer()
    response = SummaryResponse(
        summary="ok",
        technologies=["Python"],
        structure="src/api/router.py",
    )
    snapshot = RepoSnapshot(
        owner="a",
        repo="b",
        default_branch="main",
        selected_paths=["src/api/router.py"],
    )

    cleaned = sanitizer.normalize(response, snapshot)
    assert cleaned.structure.startswith("Key repository component at ")
