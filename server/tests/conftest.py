"""Só fixtures. Funções que os testes importam ficam em helpers.py."""

import jsonschema
import pytest
from helpers import load_schema


@pytest.fixture(scope="session")
def event_validator() -> jsonschema.Draft202012Validator:
    """Validador do contrato gerado a partir de contract/src/events.ts."""
    return jsonschema.Draft202012Validator(load_schema("chat-event.schema.json"))


@pytest.fixture(scope="session")
def weather_validator() -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(load_schema("weather-report.schema.json"))
