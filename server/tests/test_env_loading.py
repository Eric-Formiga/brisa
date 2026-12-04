"""O .env chega ao ambiente do processo, para bibliotecas que leem os.environ (ex.: LangSmith)."""

import os

from app.config import export_env_file

NEW = "BRISA_TEST_ONLY_NEW"
EXISTING = "BRISA_TEST_ONLY_EXISTING"


def test_env_file_fills_missing_variables_without_overriding_existing_ones(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(f"{NEW}=do-arquivo\n{EXISTING}=do-arquivo\n", encoding="utf-8")
    monkeypatch.delenv(NEW, raising=False)  # monkeypatch desfaz no fim do teste
    monkeypatch.setenv(EXISTING, "do-ambiente")

    export_env_file(env_file)

    assert os.environ[NEW] == "do-arquivo"
    assert os.environ[EXISTING] == "do-ambiente", "o ambiente (ex.: hospedagem) vale mais que o arquivo"
