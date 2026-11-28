"""Ferramenta de clima simulada: não chama nenhum serviço externo.

- Dados determinísticos por cidade (mesma cidade → mesmo clima): a demo é
  reproduzível e os testes não dependem de sorte.
- Latência artificial (5 s por padrão) para tornar visível na interface a
  transição "ferramenta executando → resultado → texto continua".
- `content_and_artifact`: o modelo lê o JSON (content) e a interface recebe o
  objeto estruturado (artifact), que vira o `output` de tool.completed.
"""

import asyncio
import hashlib
import json
import random

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from app.contract import WeatherReport

_CONDITIONS = [
    ("sunny", "Ensolarado"),
    ("partly_cloudy", "Parcialmente nublado"),
    ("cloudy", "Nublado"),
    ("rain", "Chuva"),
    ("storm", "Tempestade"),
]


class WeatherInput(BaseModel):
    city: str = Field(
        min_length=1,
        max_length=100,
        description="Nome da cidade, por exemplo 'Recife' ou 'São Paulo'.",
    )


def simulate_weather(city: str) -> WeatherReport:
    # Colapsa espaços sobrando: "  São  Paulo " dá o mesmo clima que "São Paulo".
    name = " ".join(city.split())
    rng = random.Random(hashlib.sha256(name.casefold().encode()).digest())
    condition, label = rng.choice(_CONDITIONS)
    temperature = rng.randint(8, 34)
    return WeatherReport(
        city=name,
        temperature_c=temperature,
        feels_like_c=temperature + rng.randint(-2, 3),
        condition=condition,
        condition_label=label,
        humidity_pct=rng.randint(35, 95),
        wind_kmh=rng.randint(3, 35),
        simulated=True,
    )


def create_weather_tool(delay_seconds: float = 5.0) -> BaseTool:
    # A docstring de get_weather vira a descrição da ferramenta: é o que o modelo
    # lê para decidir quando chamá-la.
    @tool("get_weather", args_schema=WeatherInput, response_format="content_and_artifact")
    async def get_weather(city: str) -> tuple[str, dict]:
        """Consulta o clima atual de uma cidade: temperatura, sensação térmica, condição do tempo, umidade e vento."""
        await asyncio.sleep(delay_seconds)
        report = simulate_weather(city).model_dump(mode="json")
        return json.dumps(report, ensure_ascii=False), report

    return get_weather
