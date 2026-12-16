from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

from app.engines.tools.registry import ToolRegistry
from app.plugins.manager import PluginManager
from app.plugins.system.nexus_tube import plugin as nexus_tube
from app.plugins.system.nexus_tube.plugin import _validate_youtube_url
from app.core.agent.runtime import (
    _media_download_reply,
    _media_search_limit,
    _media_search_query,
    _normalize_media_download_arguments,
)


def test_youtube_url_validation_accepts_video_links():
    assert _validate_youtube_url("https://www.youtube.com/watch?v=abcdefghijk")
    assert _validate_youtube_url("https://youtu.be/abcdefghijk")
    assert _validate_youtube_url("https://youtube.com/shorts/abcdefghijk")


def test_youtube_url_validation_rejects_non_youtube_and_malformed_links():
    for url in (
        "https://youtube.com.evil.example/watch?v=abcdefghijk",
        "https://example.com/watch?v=abcdefghijk",
        "file:///C:/private.mp4",
        "https://user:pass@youtube.com/watch?v=abcdefghijk",
        "https://youtube.com/watch",
    ):
        try:
            _validate_youtube_url(url)
        except ValueError:
            continue
        raise AssertionError(f"URL deveria ter sido rejeitada: {url}")


def test_media_download_request_extracts_search_terms_instead_of_a_guessed_url():
    message = "baixe musicas mais musicas do natanzinho sem baixar ja baixadas"
    query = _media_search_query(message)
    assert query.casefold() == "natanzinho"

    guessed = _normalize_media_download_arguments(
        "plugin_nexus_tube_download_youtube_audio",
        {"url": "https://www.youtube.com/watch?v=madeUp12345"},
        message,
    )
    assert guessed == {"query": "natanzinho", "limit": 3}
    hallucinated_search = _normalize_media_download_arguments(
        "plugin_nexus_tube_download_youtube_audio",
        {"query": "Taylor Swift", "url": "https://www.youtube.com/watch?v=madeUp12345"},
        message,
    )
    assert hallucinated_search == {"query": "natanzinho", "limit": 3}
    model_chosen_limit = _normalize_media_download_arguments(
        "plugin_nexus_tube_download_youtube_audio",
        {"query": "Natanzinho", "limit": 5},
        message,
    )
    assert model_chosen_limit == {"query": "natanzinho", "limit": 3}

    explicit = {"url": "https://music.youtube.com/watch?v=validID12345"}
    assert _normalize_media_download_arguments(
        "plugin_nexus_tube_download_youtube_audio",
        explicit,
        "baixe este link https://music.youtube.com/watch?v=validID12345",
    ) is explicit


def test_media_download_uses_default_count_and_respects_explicit_quantity():
    assert _media_search_limit("baixe mais músicas do Natanzinho") == 3
    assert _media_search_limit("baixe duas músicas do Natanzinho") == 2
    assert _media_search_limit("baixe 8 músicas do Natanzinho") == 5
    assert _media_search_limit("baixe cinco músicas") == 5
    assert _media_search_query("baixe duas músicas do Natanzinho") == "Natanzinho"


def test_media_download_reply_uses_verified_plugin_result_without_claiming_failure_as_success():
    assert _media_download_reply({
        "ok": False,
        "error": "Nenhuma música nova foi baixada: 30 resultados indisponíveis.",
        "downloaded": [],
    }) == "Nenhuma música nova foi baixada: 30 resultados indisponíveis."
    assert _media_download_reply({
        "ok": True,
        "downloaded": [{"markdown": "[Faixa](local-url)"}],
        "note": "1 arquivo salvo na Galeria.",
    }) == "[Faixa](local-url)\n1 arquivo salvo na Galeria."
    assert _media_download_reply(None, "Falha de rede") == "Não consegui concluir o download: Falha de rede"


def test_nexus_tube_is_enabled_and_registers_two_tools(tmp_path):
    registry = ToolRegistry()
    manager = PluginManager(
        registry=registry,
        system_dir=Path(__file__).parents[1] / "app" / "plugins" / "system",
        developer_dir=tmp_path / "plugins",
        state_path=tmp_path / "plugin-state.json",
    )
    record = manager.get_plugin("nexus_tube")
    assert record and record["enabled"] and not record["error"]
    assert set(record["tools"]) == {
        "plugin_nexus_tube_download_youtube_video",
        "plugin_nexus_tube_download_youtube_audio",
    }
    assert all(registry.get(name) for name in record["tools"])


def test_nexus_tube_tool_rejects_invalid_link_without_network(tmp_path):
    registry = ToolRegistry()
    PluginManager(
        registry=registry,
        system_dir=Path(__file__).parents[1] / "app" / "plugins" / "system",
        developer_dir=tmp_path / "plugins",
        state_path=tmp_path / "plugin-state.json",
    )
    tool = registry.get("plugin_nexus_tube_download_youtube_audio")
    assert tool is not None
    result = tool.handler({"url": "https://example.com/video"})
    assert result["ok"] is False
    assert "YouTube" in result["error"]


def test_nexus_tube_preserves_human_readable_unicode_filenames(tmp_path, monkeypatch):
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fake ffmpeg")
    monkeypatch.setattr(nexus_tube, "NEXUS_HOME", tmp_path)
    monkeypatch.setattr(nexus_tube, "_ffmpeg_path", lambda: ffmpeg)
    captured = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            captured["options"] = options

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=False):
            assert url == "https://youtu.be/pretty123456"
            assert download is True
            (music_dir / "Beyoncé - Halo [pretty123456].mp3").write_bytes(b"audio")
            return {"id": "pretty123456", "title": "Beyoncé - Halo"}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=FakeYoutubeDL))
    result = nexus_tube._download("https://youtu.be/pretty123456", "audio")

    assert result["ok"] is True
    assert result["filename"] == "Beyoncé - Halo [pretty123456].mp3"
    assert captured["options"]["restrictfilenames"] is False
    assert captured["options"]["windowsfilenames"] is True


def test_nexus_tube_search_skips_duplicates_and_continues_after_unavailable_item(tmp_path, monkeypatch):
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "Known Song [known123456].mp3").write_bytes(b"already here")
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fake ffmpeg")
    monkeypatch.setattr(nexus_tube, "NEXUS_HOME", tmp_path)
    monkeypatch.setattr(nexus_tube, "_ffmpeg_path", lambda: ffmpeg)
    registered = {}

    class Registrar:
        def register_tool(self, **tool):
            registered[tool["name"]] = tool["handler"]

    nexus_tube.register(Registrar())

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=False):
            if url.startswith("ytsearch"):
                assert url == "ytsearch30:Natanzinho"
                assert download is False
                return {"entries": [
                    {"id": "known123456", "title": "Known Song"},
                    {"id": "broken123456", "title": "Unavailable Song"},
                    {"id": "fresh123456", "title": "Fresh Song"},
                ]}
            if "broken123456" in url:
                raise RuntimeError("video is unavailable")
            target = music_dir / "Fresh Song [fresh123456].mp3"
            target.write_bytes(b"new audio")
            return {"id": "fresh123456", "title": "Fresh Song"}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=FakeYoutubeDL))
    result = registered["download_youtube_audio"]({"query": "Natanzinho", "limit": 1})

    assert result["ok"] is True, result
    assert result["downloaded_count"] == 1
    assert [item["video_id"] for item in result["skipped_existing"]] == ["known123456"]
    assert [item["video_id"] for item in result["failed"]] == ["broken123456"]
    assert result["downloaded"][0]["filename"] == "Fresh Song [fresh123456].mp3"
    assert "1 duplicata" in result["note"]
    assert "pesquisa continuou" in result["note"]


def test_nexus_tube_direct_duplicate_does_not_need_downloader_or_ffmpeg(tmp_path, monkeypatch):
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "Known Song [known123456].mp3").write_bytes(b"already here")
    monkeypatch.setattr(nexus_tube, "NEXUS_HOME", tmp_path)
    monkeypatch.setattr(nexus_tube, "_ffmpeg_path", lambda: None)
    result = nexus_tube._download("https://youtu.be/known123456", "audio")
    assert result["ok"] is True
    assert result["already_downloaded"] is True
    assert result["size_bytes"] == len(b"already here")


def test_nexus_tube_reports_all_duplicates_in_portuguese(tmp_path, monkeypatch):
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "Known Song [known123456].mp3").write_bytes(b"already here")
    monkeypatch.setattr(nexus_tube, "NEXUS_HOME", tmp_path)

    class FakeYoutubeDL:
        def __init__(self, _options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=False):
            assert url.startswith("ytsearch")
            assert download is False
            return {"entries": [{"id": "known123456", "title": "Known Song"}]}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=FakeYoutubeDL))
    result = nexus_tube._search_and_download("Known Song", "audio", limit=1)

    assert result["ok"] is True
    assert result["downloaded_count"] == 0
    assert len(result["skipped_existing"]) == 1
    assert "Nenhum download novo" in result["note"]
    assert "All found" not in result["note"]
