import atexit

from app.ecosystem.embeddings import LocalEmbeddingsEngine


def test_local_embedding_server_registers_shutdown_cleanup(monkeypatch, tmp_path):
    callbacks = []
    monkeypatch.setattr(atexit, "register", lambda callback: callbacks.append(callback))

    engine = LocalEmbeddingsEngine(tmp_path / "models", tmp_path / "engine")

    assert callbacks == [engine.stop]
