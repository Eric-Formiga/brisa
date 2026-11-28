"""Ferramenta de clima simulada."""

import json
import time

import pytest
from langchain_core.messages import ToolMessage
from pydantic import ValidationError

from app.tools.weather import create_weather_tool, simulate_weather


def test_same_city_always_gives_the_same_weather():
    assert simulate_weather("Recife") == simulate_weather("Recife")
    assert simulate_weather("  Recife ") == simulate_weather("Recife")  # espaços não mudam o resultado


def test_reports_match_the_shared_contract(weather_validator):
    for city in ("Recife", "São Paulo", "Curitiba", "Manaus", "Porto Alegre"):
        weather_validator.validate(simulate_weather(city).model_dump(mode="json"))


async def test_model_reads_json_and_interface_gets_the_artifact():
    weather = create_weather_tool(delay_seconds=0)
    message = await weather.ainvoke({"name": "get_weather", "args": {"city": "Recife"}, "id": "c1", "type": "tool_call"})

    assert isinstance(message, ToolMessage)
    assert message.artifact == simulate_weather("Recife").model_dump(mode="json")
    assert json.loads(message.content) == message.artifact  # mesmos dados para o modelo


async def test_simulated_latency():
    weather = create_weather_tool(delay_seconds=0.2)
    start = time.monotonic()
    await weather.ainvoke({"city": "Recife"})
    assert time.monotonic() - start >= 0.2


async def test_rejects_empty_city():
    with pytest.raises(ValidationError):
        await create_weather_tool(delay_seconds=0).ainvoke({"city": ""})
