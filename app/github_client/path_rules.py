from __future__ import annotations

from pathlib import PurePosixPath
from typing import Literal

from app.github_client.constants import (
    CORE_SOURCE_EXTENSIONS,
    DEPRIORITIZED_SOURCE_DIRS,
    ENTRYPOINT_FILE_STEMS,
    EXCLUDED_EXTENSIONS,
    GOVERNANCE_FILE_PREFIXES,
    HOOK_CONFIG_FILE_NAMES,
    LOCK_FILES,
    LOW_SIGNAL_DIRS,
    LOW_SIGNAL_FILE_NAMES,
    LOW_SIGNAL_TOP_LEVEL_ENTRIES,
    NON_CORE_TECHNOLOGIES,
    PATH_CATEGORY_CORE_SOURCE,
    PATH_CATEGORY_DOCS_README,
    PATH_CATEGORY_GOVERNANCE,
    PATH_CATEGORY_OTHER,
    PATH_CATEGORY_TOOLING_CONFIG,
    PATH_CATEGORY_WORKSPACE_MANIFEST,
    PREFERRED_SOURCE_DIRS,
    SECONDARY_SOURCE_DIRS,
    SOURCE_EXT_SCORES,
    TEST_OR_SPEC_FILE_MARKERS,
    TEST_OR_SPEC_SUFFIX_MARKERS,
    TOOLING_CONFIG_EXACT_NAMES,
    TOOLING_CONFIG_MARKERS,
    TOP_LEVEL_CORE_PRIORITY,
    WORKSPACE_MANIFEST_FILES,
)

PathCategory = Literal[
    "core_source",
    "workspace_manifest",
    "docs_readme",
    "tooling_config",
    "governance",
    "other",
]


def normalize_path(path: str) -> str:
    return str(PurePosixPath(path))


def path_parts(path: str) -> tuple[str, ...]:
    return PurePosixPath(path).parts


def path_name(path: str) -> str:
    return PurePosixPath(path).name.lower()


def is_test_or_spec_filename(name: str) -> bool:
    lowered = name.lower()
    if any(marker in lowered for marker in TEST_OR_SPEC_FILE_MARKERS):
        return True
    return any(marker in lowered for marker in TEST_OR_SPEC_SUFFIX_MARKERS)


def is_governance_filename(name: str) -> bool:
    lowered = name.lower()
    normalized = lowered.replace("-", "_").replace(" ", "_").replace(".", "_")
    return any(normalized.startswith(prefix) for prefix in GOVERNANCE_FILE_PREFIXES)


def is_workspace_manifest(name: str) -> bool:
    return name.lower() in WORKSPACE_MANIFEST_FILES


def is_tooling_config(name: str) -> bool:
    lowered = name.lower()
    if lowered in TOOLING_CONFIG_EXACT_NAMES:
        return True
    return any(marker in lowered for marker in TOOLING_CONFIG_MARKERS)


def is_doc_like_path(path: str) -> bool:
    posix = PurePosixPath(path)
    name = posix.name.lower()
    suffix = posix.suffix.lower()
    parts = {part.lower() for part in posix.parts}
    if name.startswith("readme") or suffix in {".md", ".rst", ".txt"}:
        return True
    if parts & {"docs", "doc", "documentation"}:
        return True
    return False


def is_core_source_path(path: str) -> bool:
    posix = PurePosixPath(path)
    suffix = posix.suffix.lower()
    if suffix not in CORE_SOURCE_EXTENSIONS:
        return False

    if is_doc_like_path(path):
        return False

    lowered_parts = {part.lower() for part in posix.parts}
    if lowered_parts & DEPRIORITIZED_SOURCE_DIRS:
        return False

    if lowered_parts & PREFERRED_SOURCE_DIRS:
        return True

    if lowered_parts & SECONDARY_SOURCE_DIRS:
        return True

    return len(posix.parts) <= 2


def classify_path(path: str) -> PathCategory:
    name = path_name(path)

    if is_workspace_manifest(name):
        return PATH_CATEGORY_WORKSPACE_MANIFEST
    if is_governance_filename(name):
        return PATH_CATEGORY_GOVERNANCE
    if is_tooling_config(name):
        return PATH_CATEGORY_TOOLING_CONFIG
    if is_doc_like_path(path):
        return PATH_CATEGORY_DOCS_README
    if is_core_source_path(path):
        return PATH_CATEGORY_CORE_SOURCE
    return PATH_CATEGORY_OTHER


def directory_signal_score(parts: tuple[str, ...]) -> int:
    lowered = tuple(part.lower() for part in parts)

    score = 0
    if any(part in PREFERRED_SOURCE_DIRS for part in lowered):
        score += 60

    if any(part in SECONDARY_SOURCE_DIRS for part in lowered):
        score += 30

    if any(part in DEPRIORITIZED_SOURCE_DIRS for part in lowered):
        score -= 35

    if any(part in LOW_SIGNAL_DIRS for part in lowered):
        score -= 30

    if any(part in {"docs", "config", "configs"} for part in lowered):
        score += 20

    return score


def path_structure_penalty(parts: tuple[str, ...]) -> int:
    depth = len(parts)
    if depth <= 4:
        return 0
    return min((depth - 4) * 8, 40)


def entrypoint_signal_score(path: str) -> int:
    stem = PurePosixPath(path).stem.lower()
    if stem in ENTRYPOINT_FILE_STEMS:
        return 30
    return 0


def top_level_bucket(path: str) -> str:
    parts = PurePosixPath(path).parts
    return parts[0].lower() if parts else ""


def subtree_bucket(path: str) -> str:
    parts = PurePosixPath(path).parts
    if not parts:
        return ""
    return "/".join(part.lower() for part in parts[:3])


def extension_bucket(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


def low_signal_filename_penalty(name: str) -> int:
    lowered = name.lower()
    if lowered in LOW_SIGNAL_FILE_NAMES:
        return -90
    if lowered.startswith("."):
        return -50
    return 0


def is_structure_top_level_entry(name: str) -> bool:
    lowered = name.lower()
    if lowered in LOW_SIGNAL_TOP_LEVEL_ENTRIES:
        return False
    if lowered in LOCK_FILES:
        return False
    if lowered in HOOK_CONFIG_FILE_NAMES:
        return False
    if lowered in LOW_SIGNAL_FILE_NAMES:
        return False
    if lowered.startswith("."):
        return False
    return True


def top_level_structure_score(entry: str, selected_top_levels: set[str]) -> int:
    lowered = entry.lower()
    score = 0

    if lowered in selected_top_levels:
        score += 80

    if lowered in TOP_LEVEL_CORE_PRIORITY:
        score += 55

    if is_workspace_manifest(lowered):
        score += 35

    if is_doc_like_path(lowered):
        score += 10

    if is_governance_filename(lowered):
        score -= 30

    if is_tooling_config(lowered):
        score -= 25

    if lowered in LOW_SIGNAL_TOP_LEVEL_ENTRIES:
        score -= 40

    return score


def is_low_signal_structure_path(path: str) -> bool:
    posix = PurePosixPath(path)
    lowered_parts = {part.lower() for part in posix.parts}
    name = posix.name.lower()

    if lowered_parts & LOW_SIGNAL_TOP_LEVEL_ENTRIES:
        return True
    if name in LOCK_FILES or name in HOOK_CONFIG_FILE_NAMES:
        return True
    if name in LOW_SIGNAL_FILE_NAMES:
        return True
    if posix.suffix.lower() in EXCLUDED_EXTENSIONS:
        return True
    if is_governance_filename(name):
        return True
    return False


def representative_structure_score(path: str) -> int:
    posix = PurePosixPath(path)
    name = posix.name.lower()
    ext = posix.suffix.lower()

    score = 0
    score += directory_signal_score(posix.parts)
    score += entrypoint_signal_score(path)
    score -= path_structure_penalty(posix.parts)

    if ext in SOURCE_EXT_SCORES:
        score += SOURCE_EXT_SCORES[ext]

    if is_doc_like_path(path):
        score -= 30
    if is_low_signal_structure_path(path):
        score -= 100
    if name.startswith("readme"):
        score -= 20

    return score


def is_non_core_technology(tech: str) -> bool:
    return tech in NON_CORE_TECHNOLOGIES
