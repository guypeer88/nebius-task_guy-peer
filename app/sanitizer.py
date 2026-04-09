from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import PurePosixPath
from typing import Iterable

from app.github_client.constants import SOURCE_EXT_TECH_MAP, TECHNOLOGY_FILE_MARKERS
from app.github_client.path_rules import is_non_core_technology
from app.models import RepoSnapshot, SummaryResponse

_MAX_FIELD_CHARS = 500
_TECH_LABEL_NORMALIZATION = {
    "yaml based configuration": "YAML",
    "yaml-based configuration": "YAML",
    "yaml configuration": "YAML",
    "yaml": "YAML",
    "nodejs": "Node.js",
    "node js": "Node.js",
    "golang": "Go",
    "c sharp": "C#",
    "c++": "C++",
}
_KNOWN_TECHNOLOGIES = set(SOURCE_EXT_TECH_MAP.values()) | set(TECHNOLOGY_FILE_MARKERS.values())


class OutputSanitizer:
    def normalize(self, response: SummaryResponse, snapshot: RepoSnapshot | None = None) -> SummaryResponse:
        summary = self._truncate(self._normalize_text(response.summary))
        technologies = self._normalize_technologies(response.technologies, snapshot)
        structure_items = self._normalize_structure_text(response.structure)
        structure_items = self._filter_low_signal_structure(structure_items, snapshot)

        tech_keys = {self._canonical(item) for item in technologies}
        structure_items = [item for item in structure_items if self._canonical(item) not in tech_keys]

        if not technologies:
            technologies = self._fallback_technologies(snapshot)
        elif snapshot is not None and len(technologies) < 2:
            technologies = self._enrich_technologies_with_snapshot(technologies, snapshot)
        structure = self._compose_structure_paragraph(structure_items)
        if not structure:
            structure = self._fallback_structure(snapshot)
        elif self._canonical(structure) in tech_keys:
            structure = self._fallback_structure(snapshot)

        if not summary:
            summary = self._fallback_summary(snapshot)
        elif snapshot is not None:
            summary = self._sanitize_summary_tech_mentions(summary, technologies, snapshot)

        return SummaryResponse(summary=summary, technologies=technologies, structure=structure)

    def _normalize_list(self, values: Iterable[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for raw in values:
            text = self._truncate(self._normalize_text(raw))
            if not text:
                continue
            key = self._canonical(text)
            if key in seen:
                continue
            seen.add(key)
            result.append(text)
        return result

    def _normalize_structure_text(self, value: str) -> list[str]:
        normalized = self._normalize_text(value)
        if not normalized:
            return []

        # Some models still return an encoded array for structure; tolerate it.
        parsed_array: list[str] | None = None
        if normalized.startswith("[") and normalized.endswith("]"):
            try:
                parsed = json.loads(normalized)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                parsed_array = [item for item in parsed if isinstance(item, str)]
        if parsed_array is not None:
            items = self._normalize_list(parsed_array)
            return [self._describe_structure_item(item) for item in items]

        split_parts = re.split(r"(?:\s*[;|]\s+|\s*(?:\n|\\n)+\s+|(?<=[.!?])\s+)", normalized)
        items = self._normalize_list(part for part in split_parts if part)
        if not items:
            return []
        return [self._describe_structure_item(item) for item in items]

    def _normalize_technologies(self, values: Iterable[str], snapshot: RepoSnapshot | None) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for raw in values:
            text = self._truncate(self._normalize_text(raw))
            if not text:
                continue

            key = self._canonical(text)
            text = _TECH_LABEL_NORMALIZATION.get(key, text)
            key = self._canonical(text)
            if key in seen:
                continue
            seen.add(key)
            result.append(text)

        has_core_runtime = any(not is_non_core_technology(item) for item in result)
        if has_core_runtime:
            result = [item for item in result if not is_non_core_technology(item)]

        if snapshot is not None and result:
            allowed = self._allowed_technologies(snapshot)
            filtered = [item for item in result if item in allowed]
            if filtered:
                result = filtered
        return result

    def _allowed_technologies(self, snapshot: RepoSnapshot) -> set[str]:
        scores: defaultdict[str, int] = defaultdict(int)
        ext_counts: Counter[str] = Counter()

        for tech in snapshot.inferred_technologies:
            scores[tech] += 5

        if snapshot.primary_language:
            scores[snapshot.primary_language] += 3

        for path in snapshot.selected_paths:
            name = PurePosixPath(path).name.lower()
            if name in TECHNOLOGY_FILE_MARKERS:
                scores[TECHNOLOGY_FILE_MARKERS[name]] += 3
            ext = PurePosixPath(path).suffix.lower()
            if ext in SOURCE_EXT_TECH_MAP:
                tech = SOURCE_EXT_TECH_MAP[ext]
                ext_counts[tech] += 1

        for tech, count in ext_counts.items():
            if count >= 2:
                scores[tech] += min(3, count - 1)

        return {tech for tech, score in scores.items() if score >= 4}

    def _fallback_summary(self, snapshot: RepoSnapshot | None) -> str:
        if snapshot is None:
            return "Repository analysis completed based on available metadata and file excerpts."
        text = f"Analyzed {snapshot.owner}/{snapshot.repo} using repository metadata, structure signals, and sampled file content."
        return self._truncate(text)

    def _fallback_technologies(self, snapshot: RepoSnapshot | None) -> list[str]:
        if snapshot and snapshot.inferred_technologies:
            return [self._truncate(self._normalize_text(x)) for x in snapshot.inferred_technologies[:6]]
        return ["Technology stack inferred from repository manifests and source file extensions."]

    def _enrich_technologies_with_snapshot(self, technologies: list[str], snapshot: RepoSnapshot) -> list[str]:
        result = list(technologies)
        allowed = self._allowed_technologies(snapshot)
        seen = {self._canonical(item) for item in result}
        for tech in snapshot.inferred_technologies:
            normalized = self._tech_normalize(tech)
            key = self._canonical(normalized)
            if key in seen:
                continue
            if normalized not in allowed:
                continue
            result.append(normalized)
            seen.add(key)
            if len(result) >= 4:
                break
        return result

    @staticmethod
    def _tech_normalize(text: str) -> str:
        key = OutputSanitizer._canonical(OutputSanitizer._normalize_text(text))
        return _TECH_LABEL_NORMALIZATION.get(key, text)

    def _fallback_structure(self, snapshot: RepoSnapshot | None) -> str:
        if snapshot and snapshot.top_level_entries:
            text = "Top-level repository layout includes: " + ", ".join(snapshot.top_level_entries[:10]) + "."
            return self._truncate(text)
        return "Repository structure inferred from the reachable file tree and representative source files."

    def _compose_structure_paragraph(self, items: list[str]) -> str:
        if not items:
            return ""

        sentences: list[str] = []
        for item in items[:5]:
            text = self._normalize_text(item)
            if not text:
                continue
            if text[-1] not in ".!?":
                text += "."
            sentences.append(text)
        if not sentences:
            return ""

        paragraph = self._normalize_text(" ".join(sentences))
        return self._truncate(paragraph)

    def _filter_low_signal_structure(
        self,
        structure: list[str],
        snapshot: RepoSnapshot | None,
    ) -> list[str]:
        if snapshot is None or not structure:
            return structure

        has_core_paths = any(
            path.lower().startswith(prefix) or f"/{prefix}" in path.lower()
            for path in snapshot.selected_paths
            for prefix in ("src/", "core/", "main/", "sdks/", "apps/", "services/")
        )
        if not has_core_paths:
            return structure

        low_signal_pattern = re.compile(r"\b(docs?/|examples?/|samples?/|demo|tutorial)\b", re.IGNORECASE)
        filtered = [item for item in structure if not low_signal_pattern.search(item)]
        result = filtered if filtered else structure
        return [self._describe_structure_item(item) for item in result]

    def _sanitize_summary_tech_mentions(
        self,
        summary: str,
        technologies: list[str],
        snapshot: RepoSnapshot,
    ) -> str:
        allowed = {self._canonical(item) for item in technologies}
        disallowed_mentioned = []
        for tech in _KNOWN_TECHNOLOGIES:
            tech_key = self._canonical(tech)
            if tech_key in allowed:
                continue
            if re.search(rf"\b{re.escape(tech)}\b", summary, re.IGNORECASE):
                disallowed_mentioned.append(tech)

        if not disallowed_mentioned:
            return summary

        parts = [f"{snapshot.owner}/{snapshot.repo} is a software repository"]
        if snapshot.description:
            parts.append(snapshot.description.strip().rstrip("."))
        if technologies:
            parts.append("Primary technologies: " + ", ".join(technologies[:4]))
        if snapshot.top_level_entries:
            parts.append("Key areas include " + ", ".join(snapshot.top_level_entries[:5]))

        rebuilt = ". ".join(part for part in parts if part).strip() + "."
        return self._truncate(self._normalize_text(rebuilt))

    @staticmethod
    def _describe_structure_item(item: str) -> str:
        text = item.strip()
        if re.fullmatch(r"[A-Za-z0-9._/\-]+", text):
            return f"Key repository component at {text}."
        return text

    @staticmethod
    def _normalize_text(text: str) -> str:
        text = text.replace("\n", " ")
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @staticmethod
    def _truncate(text: str) -> str:
        if len(text) <= _MAX_FIELD_CHARS:
            return text
        return text[: _MAX_FIELD_CHARS - 1].rstrip() + "…"

    @staticmethod
    def _canonical(text: str) -> str:
        text = text.casefold().strip()
        text = re.sub(r"[^a-z0-9]+", " ", text)
        return re.sub(r"\s+", " ", text).strip()
