from app.config import Settings
from app.fallback import FallbackSummarizer
from app.nebius_client import NebiusSummarizer
from app.prompt_builder import PromptBuilder
from app.sanitizer import OutputSanitizer


def _summarizer() -> NebiusSummarizer:
    return NebiusSummarizer(
        settings=Settings(nebius_api_key="test"),
        sanitizer=OutputSanitizer(),
        fallback=FallbackSummarizer(),
        prompt_builder=PromptBuilder(),
    )


def test_extract_json_picks_first_valid_object_from_noisy_text() -> None:
    summarizer = _summarizer()

    text = (
        "Some noisy prefix {not_json} and then valid output "
        '{"summary":"ok","technologies":["Python"],"structure":"src/main.py"}'
        " trailing text"
    )

    parsed = summarizer._extract_json(text)

    assert parsed is not None
    assert parsed["summary"] == "ok"
    assert parsed["technologies"] == ["Python"]
    assert parsed["structure"] == "src/main.py"


def test_coerce_payload_handles_legacy_structure_and_technologies_shapes() -> None:
    summarizer = _summarizer()

    payload = {
        "summary": "Repository summary",
        "technologies": "Python",
        "structure": ["src/main.py", "core/router.py"],
    }

    coerced = summarizer._coerce_payload(payload)

    assert coerced["technologies"] == ["Python"]
    assert coerced["structure"] == "src/main.py core/router.py"
