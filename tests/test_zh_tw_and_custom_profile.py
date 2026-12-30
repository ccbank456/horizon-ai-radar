"""Tests for Traditional Chinese (zh-tw) localization, ai-radar-tw profile, and config."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from src.ai.localization import LABELS, get_labels, is_cjk_zh, normalize_language
from src.ai.prompting.enrichment import artifact_language_suffix
from src.ai.summarizer import DailySummarizer
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.processing.profiles import ProfileRegistry
from src.storage.manager import StorageManager


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_zh_tw_labels_match_english_keys():
    assert "zh-tw" in LABELS
    assert set(LABELS["zh-tw"]) == set(LABELS["en"])
    assert get_labels("zh-TW")["header"] == "Horizon 每日速遞"
    assert get_labels("zh_TW")["tags"] == "標籤"
    assert get_labels("zh-Hant")["discussion"] == "社群討論"


def test_zh_tw_normalization_uses_taiwan_phrases():
    raw = "这个软件项目的网络服务器性能提升了，支持最新的AI模型。"
    converted = normalize_language(raw, "zh-tw")
    assert "軟體" in converted
    assert "網路" in converted
    assert "伺服器" in converted
    assert "效能" in converted
    assert "支援" in converted
    assert is_cjk_zh("zh-tw")
    assert is_cjk_zh("zh-Hant")


def test_artifact_language_suffix_supports_zh_tw():
    suffix = artifact_language_suffix("zh-tw")
    assert "Traditional Chinese" in suffix
    assert "`zh-tw`" in suffix


def test_ai_radar_tw_profile_loads_and_validates():
    registry = ProfileRegistry.load(REPO_ROOT / "profiles", "ai-radar-tw")
    profile = registry.get("ai-radar-tw")
    assert profile.definition.display_names["zh-tw"] == "AI 工程與系統雷達"
    assert profile.definition.content.sampling == "head-middle-tail"
    block_ids = [block.id for block in profile.definition.enrichment.blocks]
    assert block_ids == ["summary", "engineering_takeaway", "background", "community_discussion"]
    assert profile.match_prompt
    assert profile.analysis_prompt
    assert profile.enrichment_prompt


def test_daily_summarizer_renders_zh_tw_with_pangu_spacing():
    registry = ProfileRegistry.load(REPO_ROOT / "profiles", "ai-radar-tw")
    summarizer = DailySummarizer(
        profile_names=registry.names,
        profile_order=["ai-radar-tw"],
    )
    item = ContentItem(
        id="hackernews:story:99999",
        source_type=SourceType.HACKERNEWS,
        title="vLLM 0.9 launches speculative decoding",
        url="https://example.com/vllm-09",
        author="vllm-team",
        published_at=datetime(2026, 12, 29, 8, 30, tzinfo=timezone.utc),
        profile="ai-radar-tw",
        processing=ProcessingResult(
            classification=ClassificationResult(profile="ai-radar-tw", method="source_override"),
            analysis=ContentAnalysis(
                score=9.2,
                reason="Major inference latency breakthrough",
                summary="vLLM 0.9 speeds up speculative decoding by 2.1x.",
                tags=["llm-inference", "vllm", "open-source"],
            ),
            artifacts={
                "zh-tw": ContentArtifact(
                    language="zh-tw",
                    title="vLLM 0.9发布推测解码加速",
                    blocks=[
                        ContentBlock(
                            id="summary",
                            title="核心摘要",
                            content="vLLM 0.9正式支持多草稿推测解码，在H100集群上将吞吐量提升2.1倍。",
                            primary=True,
                        ),
                        ContentBlock(
                            id="engineering_takeaway",
                            title="工程啟發",
                            content="團隊可在現有OpenAI相容介面直接啟用，建議先針對長輸出工作負載進行壓測。",
                        ),
                    ],
                )
            },
        ),
    )

    markdown = asyncio.run(
        summarizer.generate_summary([item], "2026-12-29", total_fetched=42, language="zh-tw")
    )

    assert "# Horizon 每日速遞 - 2026-12-29" in markdown
    assert "從 42 則內容中篩選出 1 則重要資訊。" in markdown
    assert "## AI 工程與系統雷達" in markdown
    # s2twp conversion + Pangu spacing between ASCII and Traditional Chinese
    assert "vLLM 0.9 發布推測解碼加速" in markdown or "vLLM 0.9 釋出推測解碼加速" in markdown
    assert "正式支援" in markdown
    assert "**「工程啟發」**" in markdown
    assert "**標籤**：" in markdown or "**標籤**:" in markdown


def test_tailored_data_config_validates_against_profiles():
    for filename in ("config.json", "config.github.json"):
        storage = StorageManager(
            data_dir=str(REPO_ROOT / "data"),
            config_path=str(REPO_ROOT / "data" / filename),
        )
        config = storage.load_config()
        registry = ProfileRegistry.from_config(config, base_dir=REPO_ROOT)
        assert "zh-tw" in config.ai.languages
        assert config.processing.default_profile == "ai-radar-tw"
        assert "ai-radar-tw" in registry.ids
        assert config.webhook is not None
        assert config.webhook.url_env == "TELEGRAM_WEBHOOK_URL"


def test_telegram_webhook_redacts_bot_token_and_renders_body(monkeypatch):
    from src.services.webhook import WebhookNotifier, redact_url

    assert (
        redact_url("https://api.telegram.org/bot123456:ABC-DEF_secret/sendMessage")
        == "https://api.telegram.org/bot<redacted>/sendMessage"
    )

    monkeypatch.setenv("TELEGRAM_WEBHOOK_URL", "123456:SECRET_TOKEN")
    config = StorageManager(data_dir=str(REPO_ROOT / "data")).load_config()
    notifier = WebhookNotifier(config.webhook)
    preview = notifier.build_preview(
        {
            "message_title": "Horizon 2026-12-29 日報",
            "summary": "第一段摘要\n\n第二段詳情",
        }
    )
    assert preview["url"] == "https://api.telegram.org/bot<redacted>/sendMessage"
    assert '"chat_id": "7638749453"' in preview["body"]
    assert "Horizon 2026-12-29 日報" in preview["body"]

