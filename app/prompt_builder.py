from __future__ import annotations

from app.models import RepoSnapshot


class PromptBuilder:
    def build_messages(self, snapshot: RepoSnapshot) -> list[dict[str, str]]:
        system = {
            "role": "system",
            "content": (
                "You are a senior software engineer analyzing code repositories. "
                "Return only valid JSON with keys: summary, technologies, structure."
            ),
        }

        user = {
            "role": "user",
            "content": self.build_prompt(snapshot),
        }

        return [system, user]

    def build_prompt(self, snapshot: RepoSnapshot) -> str:
        files_section = self._render_files(snapshot)
        top_level = ", ".join(snapshot.top_level_entries[:25]) if snapshot.top_level_entries else "N/A"
        selected = ", ".join(snapshot.selected_paths[:25]) if snapshot.selected_paths else "N/A"
        topics = ", ".join(snapshot.topics[:10]) if snapshot.topics else "N/A"
        inferred = ", ".join(snapshot.inferred_technologies[:10]) if snapshot.inferred_technologies else "N/A"

        return f"""
Analyze this public GitHub repository and produce a concise, meaningful engineering summary.

Repository metadata:
- Name: {snapshot.owner}/{snapshot.repo}
- Default branch: {snapshot.default_branch}
- Description: {snapshot.description or "N/A"}
- Primary language signal: {snapshot.primary_language or "N/A"}
- Topics: {topics}
- Stars: {snapshot.stars}
- Tree truncated: {snapshot.tree_truncated}
- Partial content fetch: {snapshot.partial_content}

Repository structure signals:
- Top-level entries: {top_level}
- Selected representative paths: {selected}
- Inferred technology hints (from manifests/source evidence): {inferred}

Representative file excerpts:
{files_section}

Output requirements:
- Return valid JSON object only. No markdown, no code fences, no extra text.
- JSON schema:
  {{
    "summary": "string",
    "technologies": ["string", "..."],
    "structure": "string"
  }}
- summary must be non-empty, repository-specific, and <= 500 characters.
- technologies must be a non-empty array of core runtime technologies only; avoid weak tooling/config labels unless repository is clearly infra-only.
- technologies should normally include 2-6 items when evidence supports it, each <= 500 characters.
- structure must be a non-empty concise paragraph (<= 500 characters) explaining repository layout/components with concrete path anchors.
- Avoid one-word path-only structure phrases.
- Prefer architecture-critical paths (`src/`, `core/`, `main/`, `sdks/`, services/apps) over docs/examples/tests unless evidence is sparse.
- If mentioning technologies in summary text, only mention technologies strongly supported by evidence signals.
- Avoid repetitive wording; do not duplicate or near-duplicate content across fields.
- Focus on actual evidence from metadata, tree structure, and excerpts.
""".strip()

    def _render_files(self, snapshot: RepoSnapshot) -> str:
        if not snapshot.files:
            return "- No file excerpts available; rely on metadata and file tree."

        lines: list[str] = []
        for file in snapshot.files:
            lines.append(f"--- FILE: {file.path} ---")
            lines.append(file.excerpt.strip())
            lines.append("--- END FILE ---")

        return "\n".join(lines)
