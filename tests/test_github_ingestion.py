import httpx
import pytest
import respx

from app.config import Settings
from app.github_client import GitHubClient
from app.github_client.constants import (
    PATH_CATEGORY_CORE_SOURCE,
    PATH_CATEGORY_DOCS_README,
    PATH_CATEGORY_GOVERNANCE,
    PATH_CATEGORY_TOOLING_CONFIG,
    PATH_CATEGORY_WORKSPACE_MANIFEST,
)
from app.github_client.path_rules import (
    classify_path,
    extension_bucket,
    is_governance_filename,
    subtree_bucket,
)


@pytest.mark.asyncio
async def test_fetch_repo_snapshot_filters_and_fetches_files(respx_mock: respx.MockRouter) -> None:
    settings = Settings(nebius_api_key="test")
    client = GitHubClient(settings)

    owner = "example"
    repo = "demo"

    respx_mock.get(url__regex=rf"^https://api\.github\.com/repos/{owner}/{repo}/?$").mock(
        return_value=httpx.Response(
            200,
            json={
                "private": False,
                "default_branch": "main",
                "description": "Demo repo",
                "language": "Python",
                "topics": ["demo"],
                "stargazers_count": 42,
            },
        )
    )

    respx_mock.get(
        f"https://api.github.com/repos/{owner}/{repo}/git/trees/main",
        params={"recursive": "1"},
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "truncated": False,
                "tree": [
                    {"path": "README.md", "type": "blob", "size": 100},
                    {"path": "pyproject.toml", "type": "blob", "size": 90},
                    {"path": "src/main.py", "type": "blob", "size": 200},
                    {"path": "node_modules/lib.js", "type": "blob", "size": 100},
                    {"path": "assets/logo.png", "type": "blob", "size": 100},
                    {"path": "package-lock.json", "type": "blob", "size": 100},
                    {"path": "big/file.txt", "type": "blob", "size": 9999999},
                ],
            },
        )
    )

    respx_mock.get(f"https://raw.githubusercontent.com/{owner}/{repo}/main/README.md").mock(
        return_value=httpx.Response(200, text="# Demo\nA small repository")
    )
    respx_mock.get(f"https://raw.githubusercontent.com/{owner}/{repo}/main/pyproject.toml").mock(
        return_value=httpx.Response(200, text="[project]\nname='demo'")
    )
    respx_mock.get(f"https://raw.githubusercontent.com/{owner}/{repo}/main/src/main.py").mock(
        return_value=httpx.Response(200, text="print('hello world')")
    )

    snapshot = await client.fetch_repo_snapshot(f"https://github.com/{owner}/{repo}")

    assert snapshot.owner == owner
    assert snapshot.repo == repo
    assert snapshot.default_branch == "main"
    assert "README.md" in snapshot.selected_paths
    assert "src/main.py" in snapshot.selected_paths
    assert "node_modules/lib.js" not in snapshot.selected_paths
    assert "assets/logo.png" not in snapshot.selected_paths
    assert "package-lock.json" not in snapshot.selected_paths
    assert snapshot.files
    assert snapshot.partial_content is False


@pytest.mark.asyncio
async def test_fetch_repo_snapshot_handles_truncated_tree(respx_mock: respx.MockRouter) -> None:
    settings = Settings(nebius_api_key="test")
    client = GitHubClient(settings)

    owner = "example"
    repo = "demo"

    respx_mock.get(url__regex=rf"^https://api\.github\.com/repos/{owner}/{repo}/?$").mock(
        return_value=httpx.Response(200, json={"private": False, "default_branch": "main"})
    )

    respx_mock.get(
        f"https://api.github.com/repos/{owner}/{repo}/git/trees/main",
        params={"recursive": "1"},
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "truncated": True,
                "tree": [{"path": "README.md", "type": "blob", "size": 100}],
            },
        )
    )

    respx_mock.get(f"https://raw.githubusercontent.com/{owner}/{repo}/main/README.md").mock(
        return_value=httpx.Response(200, text="# Demo")
    )

    snapshot = await client.fetch_repo_snapshot(f"https://github.com/{owner}/{repo}")
    assert snapshot.tree_truncated is True


@pytest.mark.asyncio
async def test_fetch_file_snippets_stops_fetching_after_context_budget(respx_mock: respx.MockRouter) -> None:
    settings = Settings(
        nebius_api_key="test",
        per_file_excerpt_chars=60,
        max_total_context_chars=120,
    )
    github_client = GitHubClient(settings)
    owner = "example"
    repo = "demo"
    branch = "main"
    paths = [f"src/file_{idx}.py" for idx in range(16)]

    routes = {}
    for path in paths:
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
        routes[path] = respx_mock.get(url).mock(
            return_value=httpx.Response(200, text=("print('hello world')\n" * 20))
        )

    async with httpx.AsyncClient(timeout=5.0) as http_client:
        snippets, partial = await github_client._fetch_file_snippets(
            client=http_client,
            owner=owner,
            repo=repo,
            branch=branch,
            paths=paths,
        )

    assert partial is True
    assert len(snippets) <= 2
    # The client works in ordered batches of 8; once budget is exhausted it should not fetch later batches.
    assert routes[paths[0]].called
    assert routes[paths[7]].called
    assert routes[paths[8]].called is False
    assert routes[paths[-1]].called is False


def test_select_paths_ignores_test_and_spec_patterns() -> None:
    settings = Settings(nebius_api_key="test", max_selected_files=10)
    client = GitHubClient(settings)

    blob_items = [
        {"path": "src/runtime/engine.py", "type": "blob", "size": 120},
        {"path": "src/runtime/engine.test.py", "type": "blob", "size": 120},
        {"path": "src/worker_test.py", "type": "blob", "size": 120},
        {"path": "core/runner.spec.ts", "type": "blob", "size": 120},
        {"path": "src/worker-spec.ts", "type": "blob", "size": 120},
    ]

    selected = client._select_paths(blob_items)

    assert "src/runtime/engine.py" in selected
    assert "src/runtime/engine.test.py" not in selected
    assert "src/worker_test.py" not in selected
    assert "core/runner.spec.ts" not in selected
    assert "src/worker-spec.ts" not in selected


def test_select_paths_enforces_category_quotas_and_reserves_core() -> None:
    settings = Settings(nebius_api_key="test", max_selected_files=10)
    client = GitHubClient(settings)

    blob_items = [
        {"path": "src/core/api.py", "type": "blob", "size": 120},
        {"path": "src/core/router.py", "type": "blob", "size": 120},
        {"path": "core/main.py", "type": "blob", "size": 120},
        {"path": "main/bootstrap.ts", "type": "blob", "size": 120},
        {"path": "sdks/server/index.ts", "type": "blob", "size": 120},
        {"path": "apps/service/client.ts", "type": "blob", "size": 120},
        {"path": "package.json", "type": "blob", "size": 120},
        {"path": "pnpm-workspace.yaml", "type": "blob", "size": 120},
        {"path": "README.md", "type": "blob", "size": 120},
        {"path": "docs/README.md", "type": "blob", "size": 120},
        {"path": "docs/guide.md", "type": "blob", "size": 120},
        {"path": "eslint.config.mjs", "type": "blob", "size": 120},
        {"path": "vitest.config.ts", "type": "blob", "size": 120},
        {"path": "tsconfig.base.json", "type": "blob", "size": 120},
        {"path": "LICENSE", "type": "blob", "size": 120},
        {"path": "SECURITY.md", "type": "blob", "size": 120},
    ]

    selected = client._select_paths(blob_items)

    counts = {
        PATH_CATEGORY_CORE_SOURCE: 0,
        PATH_CATEGORY_WORKSPACE_MANIFEST: 0,
        PATH_CATEGORY_DOCS_README: 0,
        PATH_CATEGORY_TOOLING_CONFIG: 0,
        PATH_CATEGORY_GOVERNANCE: 0,
    }
    for path in selected:
        category = classify_path(path)
        if category in counts:
            counts[category] += 1

    assert len(selected) == 10
    assert counts[PATH_CATEGORY_CORE_SOURCE] >= 6
    assert counts[PATH_CATEGORY_WORKSPACE_MANIFEST] >= 2
    assert counts[PATH_CATEGORY_WORKSPACE_MANIFEST] <= 2
    assert counts[PATH_CATEGORY_DOCS_README] <= 2
    assert counts[PATH_CATEGORY_TOOLING_CONFIG] <= 3
    assert counts[PATH_CATEGORY_GOVERNANCE] <= 1


def test_select_paths_respects_subtree_and_extension_diversity_caps() -> None:
    settings = Settings(nebius_api_key="test", max_selected_files=10)
    client = GitHubClient(settings)

    blob_items = [
        {"path": f"src/core/deep/file_{i}.py", "type": "blob", "size": 120}
        for i in range(12)
    ] + [
        {"path": "core/service.ts", "type": "blob", "size": 120},
        {"path": "main/bootstrap.go", "type": "blob", "size": 120},
        {"path": "package.json", "type": "blob", "size": 120},
        {"path": "README.md", "type": "blob", "size": 120},
    ]

    selected = client._select_paths(blob_items)

    subtree_counts: dict[str, int] = {}
    ext_counts: dict[str, int] = {}
    for path in selected:
        subtree = subtree_bucket(path)
        ext = extension_bucket(path)
        subtree_counts[subtree] = subtree_counts.get(subtree, 0) + 1
        ext_counts[ext] = ext_counts.get(ext, 0) + 1

    assert subtree_counts.get("src/core/deep", 0) <= 3
    assert ext_counts.get(".py", 0) <= 4


def test_select_paths_keeps_caps_when_candidate_pool_is_smaller_than_max() -> None:
    settings = Settings(nebius_api_key="test", max_selected_files=25)
    client = GitHubClient(settings)

    blob_items = [
        {"path": "package.json", "type": "blob", "size": 120},
        {"path": "pnpm-workspace.yaml", "type": "blob", "size": 120},
        {"path": "pyproject.toml", "type": "blob", "size": 120},
        {"path": "go.mod", "type": "blob", "size": 120},
        {"path": "Cargo.toml", "type": "blob", "size": 120},
        {"path": "README.md", "type": "blob", "size": 120},
        {"path": "docs/README.md", "type": "blob", "size": 120},
        {"path": "docs/guide.md", "type": "blob", "size": 120},
        {"path": "docs/intro.md", "type": "blob", "size": 120},
        {"path": "LICENSE", "type": "blob", "size": 120},
        {"path": "SECURITY.md", "type": "blob", "size": 120},
        {"path": "eslint.config.mjs", "type": "blob", "size": 120},
        {"path": "vitest.config.ts", "type": "blob", "size": 120},
        {"path": "src/runtime/engine.py", "type": "blob", "size": 120},
        {"path": "core/api.py", "type": "blob", "size": 120},
        {"path": "main/server.ts", "type": "blob", "size": 120},
    ]

    selected = client._select_paths(blob_items)
    categories = [classify_path(path) for path in selected]

    assert len(selected) <= len(blob_items)
    assert categories.count(PATH_CATEGORY_WORKSPACE_MANIFEST) <= 4
    assert categories.count(PATH_CATEGORY_DOCS_README) <= max(2, len(selected) // 3)
    assert categories.count(PATH_CATEGORY_GOVERNANCE) <= 2


def test_select_paths_bounded_relaxation_for_large_budget() -> None:
    settings = Settings(nebius_api_key="test", max_selected_files=50)
    client = GitHubClient(settings)

    blob_items = (
        [
            {"path": f"src/runtime/service_{i}.py", "type": "blob", "size": 120}
            for i in range(30)
        ]
        + [
            {"path": f"docs/guide_{i}.md", "type": "blob", "size": 120}
            for i in range(60)
        ]
        + [
            {"path": f"config/eslint_{i}.config.js", "type": "blob", "size": 120}
            for i in range(20)
        ]
        + [
            {"path": f"LICENSE-{i}.md", "type": "blob", "size": 120}
            for i in range(10)
        ]
    )

    selected = client._select_paths(blob_items)
    categories = [classify_path(path) for path in selected]

    assert categories.count(PATH_CATEGORY_CORE_SOURCE) >= 30
    assert categories.count(PATH_CATEGORY_DOCS_README) <= 6
    assert categories.count(PATH_CATEGORY_TOOLING_CONFIG) <= 6
    assert categories.count(PATH_CATEGORY_GOVERNANCE) <= 2


def test_top_level_entries_exclude_noise_and_rank_core_higher() -> None:
    settings = Settings(nebius_api_key="test")
    client = GitHubClient(settings)

    tree_items = [
        {"path": ".gitignore", "type": "blob"},
        {"path": "LICENSE", "type": "blob"},
        {"path": "CODE_OF_CONDUCT.md", "type": "blob"},
        {"path": "README.md", "type": "blob"},
        {"path": "docs/README.md", "type": "blob"},
        {"path": "src/main.py", "type": "blob"},
        {"path": "core/service.py", "type": "blob"},
        {"path": "sdks/server/index.ts", "type": "blob"},
        {"path": "package.json", "type": "blob"},
        {"path": "eslint.config.mjs", "type": "blob"},
        {"path": "examples/demo.ts", "type": "blob"},
        {"path": "package-lock.json", "type": "blob"},
    ]

    selected_paths = [
        "src/main.py",
        "core/service.py",
        "sdks/server/index.ts",
        "package.json",
        "README.md",
    ]

    top = client._top_level_entries(tree_items, selected_paths)

    assert ".gitignore" not in top
    assert "examples" not in top
    assert "package-lock.json" not in top
    assert "src" in top
    assert "core" in top
    assert top.index("src") < top.index("README.md")


def test_governance_filename_detection_handles_hyphenated_names() -> None:
    assert is_governance_filename("CODE_OF_CONDUCT.md")
    assert is_governance_filename("code-of-conduct.md")
    assert is_governance_filename("security.txt")


def test_infer_technologies_prefers_runtime_and_excludes_weak_non_core() -> None:
    settings = Settings(nebius_api_key="test")
    client = GitHubClient(settings)

    repo_data = {"language": "TypeScript"}
    selected_paths = [
        "package.json",
        "src/server/index.ts",
        "src/server/router.ts",
        "config/app.yaml",
    ]

    technologies = client._infer_technologies(repo_data, selected_paths)

    assert "TypeScript" in technologies
    assert "Node.js" in technologies
    assert "YAML" not in technologies


def test_infer_technologies_allows_non_core_for_infra_like_repo() -> None:
    settings = Settings(nebius_api_key="test")
    client = GitHubClient(settings)

    repo_data = {}
    selected_paths = [
        "infra/main.tf",
        "infra/cluster.tf",
        "infra/cluster.yaml",
        "Dockerfile",
    ]

    technologies = client._infer_technologies(repo_data, selected_paths)

    assert "Terraform" in technologies or "Docker" in technologies
