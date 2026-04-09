from __future__ import annotations

import re

GITHUB_API_BASE = "https://api.github.com"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"

REPO_PART_RE = re.compile(r"^[A-Za-z0-9._-]+$")

PATH_CATEGORY_CORE_SOURCE = "core_source"
PATH_CATEGORY_WORKSPACE_MANIFEST = "workspace_manifest"
PATH_CATEGORY_DOCS_README = "docs_readme"
PATH_CATEGORY_TOOLING_CONFIG = "tooling_config"
PATH_CATEGORY_GOVERNANCE = "governance"
PATH_CATEGORY_OTHER = "other"

HIGH_PRIORITY_FILES = {
    "readme",
    "readme.md",
    "readme.rst",
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "package.json",
    "go.mod",
    "cargo.toml",
    "pom.xml",
    "build.gradle",
    "dockerfile",
    "makefile",
    "compose.yml",
    "docker-compose.yml",
}

LOCK_FILES = {
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "bun.lockb",
    "pipfile.lock",
    "cargo.lock",
}

WORKSPACE_MANIFEST_FILES = {
    "package.json",
    "pnpm-workspace.yaml",
    "pnpm-workspace.yml",
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "go.mod",
    "cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
    "mix.exs",
}

GOVERNANCE_FILE_PREFIXES = (
    "license",
    "code_of_conduct",
    "security",
    "contributing",
    "citation",
    "changelog",
    "support",
    "owners",
)

TOOLING_CONFIG_MARKERS = (
    "eslint",
    "prettier",
    "vitest",
    "jest",
    "lefthook",
    "tsconfig",
    "babel",
    "webpack",
    "rollup",
    "vite",
    "pytest",
    "ruff",
    "mypy",
    "lint",
)

TOOLING_CONFIG_EXACT_NAMES = {
    "makefile",
    "dockerfile",
    "compose.yml",
    "docker-compose.yml",
    "lefthook.yml",
    "lefthook.yaml",
    ".lefthook.yml",
    ".lefthook.yaml",
    ".pre-commit-config.yaml",
    ".pre-commit-config.yml",
}

EXCLUDED_DIRS = {
    ".git",
    ".github",
    ".venv",
    "venv",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "target",
    "coverage",
    "__pycache__",
    ".idea",
    ".vscode",
}

PREFERRED_SOURCE_DIRS = {
    "core",
    "main",
    "src",
}

SECONDARY_SOURCE_DIRS = {
    "app",
    "lib",
    "cmd",
    "server",
    "client",
    "pkg",
    "sdks",
    "services",
    "apps",
}

DEPRIORITIZED_SOURCE_DIRS = {
    "test",
    "tests",
    "__tests__",
    "spec",
    "specs",
}

TEST_OR_SPEC_FILE_MARKERS = (".test.", ".spec.")
TEST_OR_SPEC_SUFFIX_MARKERS = ("_test.", "-test.", "_spec.", "-spec.")

LOW_SIGNAL_DIRS = {
    "examples",
    "example",
    "samples",
    "sample",
    "bench",
    "benchmarks",
    "fixtures",
    "fixture",
    "mocks",
    "mock",
}

ENTRYPOINT_FILE_STEMS = {
    "main",
    "app",
    "server",
    "client",
    "index",
    "run",
    "start",
    "cli",
    "bootstrap",
    "entrypoint",
    "router",
    "api",
}

LOW_SIGNAL_FILE_NAMES = {
    "agents.md",
    "claude.md",
    ".gitignore",
    ".gitattributes",
    ".prettierignore",
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.js",
    ".prettierrc.cjs",
    ".eslintrc",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".editorconfig",
    ".npmrc",
    ".nvmrc",
    ".ruby-version",
    ".python-version",
    ".releaserc",
    ".releaserc.json",
}

LOW_SIGNAL_TOP_LEVEL_ENTRIES = {
    "examples",
    "example",
    "samples",
    "sample",
    "fixtures",
    "fixture",
    "mocks",
    "mock",
    "benchmarks",
    "benchmark",
    "tests",
    "test",
    "__tests__",
    "specs",
    "spec",
}

TOP_LEVEL_CORE_PRIORITY = {
    "src",
    "core",
    "main",
    "sdks",
    "apps",
    "services",
    "pkg",
    "cmd",
    "lib",
    "server",
    "client",
}

HOOK_CONFIG_FILE_NAMES = {
    "lefthook.yml",
    "lefthook.yaml",
    ".lefthook.yml",
    ".lefthook.yaml",
    ".pre-commit-config.yaml",
    ".pre-commit-config.yml",
}

EXCLUDED_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".pdf",
    ".mp3",
    ".mp4",
    ".mov",
    ".zip",
    ".gz",
    ".tar",
    ".jar",
    ".class",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".lock",
}

SOURCE_EXT_SCORES = {
    ".py": 70,
    ".ts": 70,
    ".tsx": 70,
    ".js": 65,
    ".jsx": 65,
    ".go": 65,
    ".rs": 65,
    ".java": 60,
    ".kt": 60,
    ".swift": 60,
    ".rb": 60,
    ".php": 60,
    ".cs": 60,
    ".cpp": 55,
    ".c": 55,
    ".h": 55,
    ".sql": 55,
    ".yaml": 50,
    ".yml": 50,
    ".toml": 50,
    ".json": 45,
    ".md": 45,
}

CORE_SOURCE_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".swift",
    ".rb",
    ".php",
    ".cs",
    ".cpp",
    ".c",
    ".h",
    ".sql",
}

SOURCE_EXT_TECH_MAP = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".sql": "SQL",
    ".tf": "Terraform",
    ".yaml": "YAML",
    ".yml": "YAML",
}

TECHNOLOGY_FILE_MARKERS = {
    "package.json": "Node.js",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "setup.py": "Python",
    "go.mod": "Go",
    "cargo.toml": "Rust",
    "pom.xml": "Java",
    "build.gradle": "Java",
    "dockerfile": "Docker",
    "terraform": "Terraform",
}

NON_CORE_TECHNOLOGIES = {
    "YAML",
    "Docker",
    "Terraform",
}
