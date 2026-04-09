from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath

from app.github_client.constants import SOURCE_EXT_TECH_MAP
from app.github_client.path_rules import representative_structure_score
from app.github_client.path_rules import is_non_core_technology
from app.models import RepoSnapshot, SummaryResponse


class FallbackSummarizer:
    def summarize(self, snapshot: RepoSnapshot) -> SummaryResponse:
        summary = self._build_summary(snapshot)
        technologies = self._build_technologies(snapshot)
        structure = self._build_structure(snapshot)
        return SummaryResponse(summary=summary, technologies=technologies, structure=structure)

    def _build_summary(self, snapshot: RepoSnapshot) -> str:
        parts = [f"{snapshot.owner}/{snapshot.repo} appears to be a public software repository"]
        if snapshot.description:
            description = " ".join(snapshot.description.strip().split())
            parts.append(f"Repository description: {description.rstrip('.')}")
        if snapshot.primary_language:
            parts.append(f"with {snapshot.primary_language} as a primary language signal")
        if snapshot.top_level_entries:
            top = ", ".join(snapshot.top_level_entries[:6])
            parts.append(f"and a top-level layout including {top}")
        if snapshot.partial_content:
            parts.append("Some files were unavailable, so analysis is based on accessible metadata and excerpts")
        return ". ".join(parts).strip() + "."

    def _build_technologies(self, snapshot: RepoSnapshot) -> list[str]:
        technologies: list[str] = []

        for tech in snapshot.inferred_technologies:
            if tech not in technologies:
                technologies.append(tech)

        has_core_signal = any(not is_non_core_technology(tech) for tech in technologies)

        ext_counter: Counter[str] = Counter()
        for path in snapshot.selected_paths:
            ext = PurePosixPath(path).suffix.lower()
            if ext in SOURCE_EXT_TECH_MAP:
                ext_counter[SOURCE_EXT_TECH_MAP[ext]] += 1

        for label, count in ext_counter.most_common(6):
            if count < 2:
                continue
            if has_core_signal and is_non_core_technology(label):
                continue
            if label not in technologies:
                technologies.append(label)

        if not technologies:
            technologies.append("No explicit stack marker found; likely a mixed technology repository")
        return technologies[:8]

    def _build_structure(self, snapshot: RepoSnapshot) -> str:
        structure_parts: list[str] = []
        representative_paths = self._representative_structure_paths(snapshot.selected_paths)

        if snapshot.top_level_entries:
            structure_parts.append(
                "Top-level organization includes: "
                + ", ".join(snapshot.top_level_entries[:10])
                + "."
            )

        if representative_paths:
            structure_parts.append(
                "Representative files reviewed: "
                + ", ".join(representative_paths[:8])
                + "."
            )

        if snapshot.files:
            structure_parts.append(
                f"Analyzed {len(snapshot.files)} textual file excerpts sampled from the repository tree."
            )

        if not structure_parts:
            structure_parts.append(
                "Repository structure could not be fully expanded; analysis used available repository metadata."
            )

        text = " ".join(structure_parts)
        if len(text) <= 500:
            return text
        return text[:499].rstrip() + "…"

    def _representative_structure_paths(self, paths: list[str]) -> list[str]:
        if not paths:
            return []
        ranked = sorted(paths, key=lambda path: (-representative_structure_score(path), path))
        return ranked
