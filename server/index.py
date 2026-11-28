"""Ponto de entrada para hospedagens que procuram uma variável `app` (ex.: Vercel).

Fica fora de app/main.py de propósito: criar o app lê a configuração e exige a
chave da OpenAI, e os testes importam app.main sem chave nenhuma.
Localmente continue usando: uvicorn app.main:create_app --factory
"""

from app.main import create_app

app = create_app()
