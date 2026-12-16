from app.providers.hardware import recommend_local_models


def test_recommends_models_by_memory_fit_and_local_measurement():
    models = [
        {
            "filename": "small.gguf",
            "alias": "small-3b",
            "size_gb": 2.0,
            "profile": {"context_window": 4096},
        },
        {
            "filename": "measured.gguf",
            "alias": "measured-3b",
            "size_gb": 2.0,
            "profile": {
                "context_window": 4096,
                "benchmark": {"generation_tokens_per_second": 5.1},
            },
        },
        {"filename": "large.gguf", "alias": "large-7b", "size_gb": 7.0, "profile": {"context_window": 4096}},
    ]
    hardware = {"vram_total_mb": 8192, "vram_free_mb": 8192, "free_ram_gb": 16}

    ranked = recommend_local_models(models, hardware)

    assert [item["alias"] for item in ranked] == ["measured-3b", "small-3b", "large-7b"]
    assert ranked[0]["fit"] == "gpu"
    assert ranked[0]["measured_here"] is True
    assert ranked[0]["measured_tps"] == 5.1
    assert ranked[-1]["fit"] == "hybrid"


def test_distinguishes_vram_in_use_from_insufficient_total_memory():
    model = {"filename": "model.gguf", "alias": "model-3b", "size_gb": 2.5, "profile": {"context_window": 4096}}

    can_fit_after_unload = recommend_local_models(
        [model], {"vram_total_mb": 8192, "vram_free_mb": 1024, "free_ram_gb": 16}
    )[0]
    hybrid = recommend_local_models(
        [model], {"vram_total_mb": 3000, "vram_free_mb": 3000, "free_ram_gb": 16}
    )[0]
    insufficient = recommend_local_models(
        [model], {"vram_total_mb": 2048, "vram_free_mb": 2048, "free_ram_gb": 2}
    )[0]

    assert can_fit_after_unload["fit"] == "gpu_after_unload"
    assert hybrid["fit"] == "hybrid"
    assert insufficient["fit"] == "insufficient"
