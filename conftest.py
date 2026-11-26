import pytest


@pytest.fixture(autouse=True)
def set_env_variables(monkeypatch):
    monkeypatch.setenv("GENERATION_BACKEND", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_URL", "https://example.test/v1")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
