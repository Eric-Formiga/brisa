"""Ferramentas disponíveis para o agente. Ferramenta nova = um módulo aqui + uma linha abaixo."""

from langchain_core.tools import BaseTool

from app.tools.weather import create_weather_tool


def default_tools() -> list[BaseTool]:
    return [create_weather_tool()]
