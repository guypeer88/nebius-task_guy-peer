from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from math import floor
from pathlib import PurePosixPath
from urllib.parse import quote, urlparse

import httpx

from app.config import Settings
from app.github_client.constants import (
    EXCLUDED_DIRS,
    EXCLUDED_EXTENSIONS,
    GITHUB_API_BASE,
    GITHUB_RAW_BASE,
    HIGH_PRIORITY_FILES,
    LOCK_FILES,
    NON_CORE_TECHNOLOGIES,
    PATH_CATEGORY_CORE_SOURCE,
    PATH_CATEGORY_DOCS_README,
    PATH_CATEGORY_GOVERNANCE,
    PATH_CATEGORY_OTHER,
    PATH_CATEGORY_TOOLING_CONFIG,
    PATH_CATEGORY_WORKSPACE_MANIFEST,
    REPO_PART_RE,
    SOURCE_EXT_SCORES,
    SOURCE_EXT_TECH_MAP,
    TECHNOLOGY_FILE_MARKERS,
)
from app.github_client.path_rules import (
    PathCategory,
    classify_path,
    directory_signal_score,
    entrypoint_signal_score,
    is_non_core_technology,
    is_structure_top_level_entry,
    is_test_or_spec_filename,
    low_signal_filename_penalty,
    path_structure_penalty,
    top_level_bucket,
    top_level_structure_score,
)
from app.models import RepoFileSnippet, RepoSnapshot, RepositoryValidationError, UpstreamAPIError


@dataclass(frozen=True)
class PathCandidate:
    path: str
    score: int
    category: PathCategory
    top_level: str
    subtree: str
    extension: str
    size: int


def parse_github_repository(github_url: str) -> tuple[str, str]:
    parsed = urlparse(github_url)
    if parsed.scheme not in {"http", "https"}:
        raise RepositoryValidationError("GitHub URL must use http or https.")

    host = parsed.netloc.lower()
    if host == "www.github.com":
        host = "github.com"
    if host != "github.com":
        raise RepositoryValidationError("Only github.com repository URLs are supported.")

    raw_path = parsed.path.strip().strip("/")
    parts = [segment for segment in raw_path.split("/") if segment]
    if len(parts) < 2:
        raise RepositoryValidationError("GitHub URL must include both owner and repository name.")
    if len(parts) > 2:
        raise RepositoryValidationError("GitHub URL must point to a repository root (owner/repo).")

    owner = parts[0].strip()
    repo = parts[1].strip()
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not owner or not repo:
        raise RepositoryValidationError("Invalid GitHub repository URL.")

    if not REPO_PART_RE.match(owner) or not REPO_PART_RE.match(repo):
        raise RepositoryValidationError("GitHub owner/repository contains invalid characters.")

    return owner, repo


class GitHubClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def fetch_repo_snapshot(self, github_url: str) -> RepoSnapshot:
        owner, repo = parse_github_repository(github_url)
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "nebius-academy-summarizer",
        }

        async with httpx.AsyncClient(
            timeout=self._settings.github_timeout_seconds,
            follow_redirects=True,
            headers=headers,
        ) as client:
            repo_data = await self._fetch_json(client, f"{GITHUB_API_BASE}/repos/{owner}/{repo}")
            if repo_data.get("private"):
                raise RepositoryValidationError("Only public repositories are supported.")

            default_branch = repo_data.get("default_branch")
            if not default_branch:
                raise UpstreamAPIError("GitHub repository does not have a default branch.")

            tree_data = await self._fetch_json(
                client,
                f"{GITHUB_API_BASE}/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1",
            )
            tree_items = tree_data.get("tree", [])
            blob_items = [item for item in tree_items if item.get("type") == "blob"]

            selected_paths = self._select_paths(blob_items)
            snippets, partial_content = await self._fetch_file_snippets(
                client=client,
                owner=owner,
                repo=repo,
                branch=default_branch,
                paths=selected_paths,
            )

            inferred_tech = self._infer_technologies(repo_data, selected_paths)

            return RepoSnapshot(
                owner=owner,
                repo=repo,
                default_branch=default_branch,
                description=repo_data.get("description") or "",
                primary_language=repo_data.get("language"),
                topics=repo_data.get("topics") or [],
                stars=repo_data.get("stargazers_count") or 0,
                top_level_entries=self._top_level_entries(tree_items, selected_paths),
                selected_paths=selected_paths,
                files=snippets,
                tree_truncated=bool(tree_data.get("truncated")),
                partial_content=partial_content,
                inferred_technologies=inferred_tech,
            )

    async def _fetch_json(self, client: httpx.AsyncClient, url: str) -> dict:
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            raise UpstreamAPIError("Failed to contact GitHub API.") from exc

        if response.status_code == 404:
            raise RepositoryValidationError("Repository not found or not publicly accessible.")
        if response.status_code == 403:
            raise UpstreamAPIError("GitHub API rate limit reached or access denied.")
        if response.status_code >= 400:
            raise UpstreamAPIError(f"GitHub API request failed with status {response.status_code}.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise UpstreamAPIError("GitHub API returned invalid JSON.") from exc

        return payload

    def _select_paths(self, blob_items: list[dict]) -> list[str]:
        candidates: list[PathCandidate] = []

        for item in blob_items:
            candidate = self._build_candidate(item)
            if candidate is not None:
                candidates.append(candidate)

        candidates.sort(key=lambda c: (-c.score, c.path))
        max_files = self._settings.max_selected_files
        selection_target = min(max_files, len(candidates))

        available_manifests = sum(
            1 for candidate in candidates if candidate.category == PATH_CATEGORY_WORKSPACE_MANIFEST
        )

        min_core_source = max(1, floor(0.60 * max_files))
        min_workspace_manifest = min(2, available_manifests)
        max_workspace_manifest = max(
            min_workspace_manifest,
            min(6, max(2, round(0.15 * max_files))),
        )
        category_limits = {
            PATH_CATEGORY_DOCS_README: min(2, max(1, round(0.10 * max_files))),
            PATH_CATEGORY_TOOLING_CONFIG: min(3, max(1, round(0.10 * max_files))),
            PATH_CATEGORY_GOVERNANCE: 1,
            PATH_CATEGORY_WORKSPACE_MANIFEST: max_workspace_manifest,
            PATH_CATEGORY_CORE_SOURCE: max_files,
        }

        max_per_top_level = max(3, floor(0.35 * max_files))
        max_per_subtree = 3
        max_per_extension = max(4, floor(0.30 * max_files))

        selected_paths: list[str] = []
        selected_set: set[str] = set()
        category_counts: dict[str, int] = defaultdict(int)
        top_level_counts: dict[str, int] = defaultdict(int)
        subtree_counts: dict[str, int] = defaultdict(int)
        extension_counts: dict[str, int] = defaultdict(int)

        def can_pick(
            candidate: PathCandidate,
            *,
            enforce_top_level: bool = True,
            enforce_subtree: bool = True,
            enforce_extension: bool = True,
        ) -> bool:
            if candidate.path in selected_set:
                return False

            limit = category_limits.get(candidate.category, max_files)
            if category_counts[candidate.category] >= limit:
                return False

            if enforce_top_level and top_level_counts[candidate.top_level] >= max_per_top_level:
                return False

            if enforce_subtree and candidate.subtree and subtree_counts[candidate.subtree] >= max_per_subtree:
                return False

            if enforce_extension and candidate.extension and extension_counts[candidate.extension] >= max_per_extension:
                return False

            return True

        def pick(
            candidate: PathCandidate,
            *,
            enforce_top_level: bool = True,
            enforce_subtree: bool = True,
            enforce_extension: bool = True,
        ) -> bool:
            if not can_pick(
                candidate,
                enforce_top_level=enforce_top_level,
                enforce_subtree=enforce_subtree,
                enforce_extension=enforce_extension,
            ):
                return False
            selected_paths.append(candidate.path)
            selected_set.add(candidate.path)
            category_counts[candidate.category] += 1
            top_level_counts[candidate.top_level] += 1
            if candidate.subtree:
                subtree_counts[candidate.subtree] += 1
            if candidate.extension:
                extension_counts[candidate.extension] += 1
            return True

        # Stage 1: reserve workspace manifests.
        for candidate in candidates:
            if len(selected_paths) >= selection_target:
                break
            if category_counts[PATH_CATEGORY_WORKSPACE_MANIFEST] >= min_workspace_manifest:
                break
            if candidate.category == PATH_CATEGORY_WORKSPACE_MANIFEST:
                pick(candidate)

        # Stage 2: reserve core runtime source files.
        for candidate in candidates:
            if len(selected_paths) >= selection_target:
                break
            if category_counts[PATH_CATEGORY_CORE_SOURCE] >= min_core_source:
                break
            if candidate.category == PATH_CATEGORY_CORE_SOURCE:
                pick(
                    candidate,
                    enforce_top_level=False,
                    enforce_subtree=True,
                    enforce_extension=False,
                )

        # Stage 3: fill remaining slots while respecting all caps.
        def fill_remaining(
            *,
            enforce_top_level: bool = True,
            enforce_subtree: bool = True,
            enforce_extension: bool = True,
            category_filter: set[str] | None = None,
        ) -> bool:
            progressed = False
            for candidate in candidates:
                if len(selected_paths) >= selection_target:
                    break
                if category_filter and candidate.category not in category_filter:
                    continue
                if pick(
                    candidate,
                    enforce_top_level=enforce_top_level,
                    enforce_subtree=enforce_subtree,
                    enforce_extension=enforce_extension,
                ):
                    progressed = True
            return progressed

        fill_remaining()

        # Stage 3b: relax diversity for core/manifest/other before widening non-core categories.
        if max_files >= 30 and len(selected_paths) < selection_target:
            prioritized = {
                PATH_CATEGORY_CORE_SOURCE,
                PATH_CATEGORY_WORKSPACE_MANIFEST,
                PATH_CATEGORY_OTHER,
            }
            relax_steps = (
                (True, True, False),
                (True, False, False),
                (False, False, False),
            )
            for enforce_top_level, enforce_subtree, enforce_extension in relax_steps:
                if len(selected_paths) >= selection_target:
                    break
                fill_remaining(
                    enforce_top_level=enforce_top_level,
                    enforce_subtree=enforce_subtree,
                    enforce_extension=enforce_extension,
                    category_filter=prioritized,
                )

        # Stage 4: controlled category relaxation if strict caps still underfill.
        max_relaxed_limits = {
            PATH_CATEGORY_DOCS_README: min(6, max(3, round(0.12 * max_files))),
            PATH_CATEGORY_TOOLING_CONFIG: min(6, max(4, round(0.12 * max_files))),
            PATH_CATEGORY_GOVERNANCE: 2,
        }

        while len(selected_paths) < selection_target:
            progress = False
            for relaxed_category in (
                PATH_CATEGORY_DOCS_README,
                PATH_CATEGORY_TOOLING_CONFIG,
                PATH_CATEGORY_GOVERNANCE,
            ):
                if category_limits[relaxed_category] >= max_relaxed_limits[relaxed_category]:
                    continue
                category_limits[relaxed_category] += 1
                if fill_remaining():
                    progress = True
                if len(selected_paths) >= selection_target:
                    break

            if not progress:
                break

        return selected_paths

    def _build_candidate(self, item: dict) -> PathCandidate | None:
        path = item.get("path")
        if not path:
            return None

        size = int(item.get("size") or 0)
        if size > self._settings.max_file_size_bytes:
            return None

        posix = PurePosixPath(path)
        parts = tuple(posix.parts)
        name = posix.name.lower()
        ext = posix.suffix.lower()
        lowered_parts = tuple(part.lower() for part in parts)
        if self._is_excluded(lowered_parts=lowered_parts, name=name, ext=ext):
            return None

        category = classify_path(path)
        score = self._score_path(
            path=path,
            parts=parts,
            name=name,
            ext=ext,
            category=category,
        )
        if score <= 0:
            return None

        return PathCandidate(
            path=path,
            score=score,
            category=category,
            top_level=lowered_parts[0] if lowered_parts else "",
            subtree="/".join(lowered_parts[:3]) if lowered_parts else "",
            extension=ext,
            size=size,
        )

    def _is_excluded(self, *, lowered_parts: tuple[str, ...], name: str, ext: str) -> bool:
        if any(part in EXCLUDED_DIRS for part in lowered_parts):
            return True
        if is_test_or_spec_filename(name):
            return True
        if name in LOCK_FILES:
            return True
        if ext in EXCLUDED_EXTENSIONS:
            return True
        return False

    def _score_path(
        self,
        *,
        path: str,
        parts: tuple[str, ...],
        name: str,
        ext: str,
        category: PathCategory,
    ) -> int:
        score = 0

        if name in HIGH_PRIORITY_FILES or name.startswith("readme"):
            score += 120

        if ext in SOURCE_EXT_SCORES:
            score += SOURCE_EXT_SCORES[ext]

        if len(parts) <= 2:
            score += 15

        score += directory_signal_score(parts)
        score += entrypoint_signal_score(path)
        score += low_signal_filename_penalty(name)
        score -= path_structure_penalty(parts)

        if category == PATH_CATEGORY_CORE_SOURCE:
            score += 75
        elif category == PATH_CATEGORY_WORKSPACE_MANIFEST:
            score += 65
        elif category == PATH_CATEGORY_DOCS_README:
            score -= 20
        elif category == PATH_CATEGORY_TOOLING_CONFIG:
            score -= 25
        elif category == PATH_CATEGORY_GOVERNANCE:
            score -= 35

        return score

    async def _fetch_file_snippets(
        self,
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        branch: str,
        paths: list[str],
    ) -> tuple[list[RepoFileSnippet], bool]:
        concurrency = 8

        async def fetch_one(path: str) -> tuple[str, str, bool] | None:
            encoded_path = quote(path, safe="/")
            url = f"{GITHUB_RAW_BASE}/{owner}/{repo}/{branch}/{encoded_path}"
            try:
                response = await client.get(url)
            except httpx.HTTPError:
                return None

            if response.status_code != 200:
                return None

            raw = response.content
            if not raw or self._looks_binary(raw):
                return None

            try:
                content = raw.decode("utf-8")
            except UnicodeDecodeError:
                return None

            content = content.replace("\x00", "")
            if not content.strip():
                return None

            excerpt_limit = self._settings.per_file_excerpt_chars
            truncated = len(content) > excerpt_limit
            excerpt = content[:excerpt_limit]
            return path, excerpt, truncated

        snippets: list[RepoFileSnippet] = []
        partial = False
        total_chars = 0
        max_total = self._settings.max_total_context_chars
        index = 0

        while index < len(paths):
            if total_chars >= max_total:
                partial = True
                break

            batch_paths = paths[index : index + concurrency]
            index += len(batch_paths)
            results = await asyncio.gather(*(fetch_one(path) for path in batch_paths), return_exceptions=False)
            by_path = {item[0]: item for item in results if item is not None}

            for path in batch_paths:
                item = by_path.get(path)
                if item is None:
                    partial = True
                    continue

                _, excerpt, truncated = item
                remaining = max_total - total_chars
                if remaining <= 0:
                    partial = True
                    break

                if len(excerpt) > remaining:
                    excerpt = excerpt[:remaining]
                    truncated = True
                    partial = True

                snippets.append(RepoFileSnippet(path=path, excerpt=excerpt, truncated=truncated))
                total_chars += len(excerpt)

            if partial and total_chars >= max_total:
                break

        if index < len(paths):
            partial = True

        return snippets, partial

    @staticmethod
    def _looks_binary(raw: bytes) -> bool:
        if b"\x00" in raw:
            return True
        sample = raw[:2048]
        if not sample:
            return False
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError:
            return True
        return False

    def _top_level_entries(self, tree_items: list[dict], selected_paths: list[str]) -> list[str]:
        selected_top_levels = {top_level_bucket(path) for path in selected_paths}

        entries: set[str] = set()
        for item in tree_items:
            path = item.get("path")
            if not path:
                continue
            first = path.split("/")[0]
            if not is_structure_top_level_entry(first):
                continue
            entries.add(first)

        scored: list[tuple[int, str, PathCategory]] = [
            (top_level_structure_score(entry, selected_top_levels), entry, classify_path(entry))
            for entry in entries
        ]
        scored.sort(key=lambda item: (-item[0], item[1].lower()))

        has_strong_architecture_signal = any(
            category not in {PATH_CATEGORY_DOCS_README, PATH_CATEGORY_TOOLING_CONFIG, PATH_CATEGORY_GOVERNANCE}
            and (entry.lower() in selected_top_levels or score >= 35)
            for score, entry, category in scored
        )

        if has_strong_architecture_signal:
            filtered: list[tuple[int, str, PathCategory]] = []
            docs_like_count = 0
            for score, entry, category in scored:
                if category in {PATH_CATEGORY_GOVERNANCE, PATH_CATEGORY_TOOLING_CONFIG}:
                    continue
                if category == PATH_CATEGORY_DOCS_README:
                    if docs_like_count >= 1:
                        continue
                    docs_like_count += 1
                filtered.append((score, entry, category))
            scored = filtered

        if any(score > 0 for score, _, _ in scored):
            scored = [item for item in scored if item[0] >= 0]

        return [entry for _, entry, _ in scored[:40]]

    def _infer_technologies(self, repo_data: dict, selected_paths: list[str]) -> list[str]:
        scores: dict[str, int] = defaultdict(int)
        source_counts: dict[str, int] = defaultdict(int)

        language = repo_data.get("language")
        if isinstance(language, str) and language:
            scores[language] += 2

        for path in selected_paths:
            name = PurePosixPath(path).name.lower()
            category = classify_path(path)

            if name in TECHNOLOGY_FILE_MARKERS:
                scores[TECHNOLOGY_FILE_MARKERS[name]] += 3

            ext = PurePosixPath(path).suffix.lower()
            if ext in SOURCE_EXT_TECH_MAP:
                tech = SOURCE_EXT_TECH_MAP[ext]
                if category == PATH_CATEGORY_CORE_SOURCE:
                    if source_counts[tech] < 4:
                        scores[tech] += 1
                        source_counts[tech] += 1
                elif tech in NON_CORE_TECHNOLOGIES and source_counts[tech] < 2:
                    scores[tech] += 1
                    source_counts[tech] += 1

            if name == "dockerfile" and source_counts["Docker"] < 2:
                scores["Docker"] += 1
                source_counts["Docker"] += 1

        eligible = [tech for tech, score in scores.items() if score >= 3]
        eligible.sort(key=lambda tech: (-scores[tech], tech))

        core = [tech for tech in eligible if not is_non_core_technology(tech)]
        non_core = [tech for tech in eligible if is_non_core_technology(tech)]

        if core:
            result = core
        else:
            infra_non_core = [tech for tech, score in scores.items() if is_non_core_technology(tech) and score >= 2]
            infra_non_core.sort(key=lambda tech: (-scores[tech], tech))
            result = infra_non_core if infra_non_core else non_core

        if not result and isinstance(language, str) and language:
            result = [language]

        return result[:12]
