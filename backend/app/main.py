"""Ponto de entrada do backend. Rode com: uv run uvicorn app.main:app --reload"""

import os
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agenda.erros import AgendaError
from app.api import admin, agenda, auth, campanhas, canais, configuracoes, health, notificacoes, observacoes, painel, pergunte, relatorios, site, tratamentos, webhooks
from app.canais.conexao import atualizar_webhooks
from app.config import get_settings
from app.core import cache
from app.core.producao import problemas
from app.db import fechar_pool
from app.eventos import distribuidor
from app.mensagens.agendador import agendador
from app.painel_web import servir_materiais, servir_painel

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if erros := problemas(settings):  # Etapa 8B: em produção, configuração ruim = não sobe
        raise RuntimeError("Configuração de produção incompleta:\n- " + "\n- ".join(erros))
    if settings.database_url:
        distribuidor.iniciar(settings.database_url)  # tempo real: escuta avisos do banco
        if settings.mensagens_automaticas and settings.waha_api_url:
            agendador.iniciar()  # lembretes, avisos e aniversários (Etapa 6)
        # D86: clínicas já ligadas passam a avisar entregue/lida (sem travar a subida)
        threading.Thread(target=atualizar_webhooks, name="atualizar-webhooks", daemon=True).start()
    yield
    agendador.parar()
    distribuidor.parar()
    fechar_pool()


app = FastAPI(
    title="Ísis API", version="0.8.0", lifespan=lifespan,
    # Em produção a documentação interativa da API fica desligada (não expõe o mapa das rotas)
    docs_url=None if settings.producao else "/docs",
    redoc_url=None if settings.producao else "/redoc",
    openapi_url=None if settings.producao else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_OPERACIONAL_RE = re.compile(
    r"^/api/(?:web/|clinics/[^/]+/(?:appointments|patients|conversations|notificacoes|tratamentos|campanhas|relatorios|pergunte|outbound|observacoes)(?:/|$))"
)
_CLINICA_RE = re.compile(r"^/api/clinics/([^/]+)/(?:config|whatsapp|canais|logo|primeiros-passos|site|ia|uso-ia|mensagens|professionals|services)(?:/|$)")


def _invalidar_cache_da_rota(caminho: str) -> None:
    """Gravações operacionais (agenda, chat, pacientes, notificações) não alteram usuário nem config da clínica."""
    if _OPERACIONAL_RE.match(caminho):
        return
    if m := _CLINICA_RE.match(caminho):
        cid = m.group(1)
        cache.invalidar(f"clinica:{cid}", f"clinica_base:{cid}", f"cadastros:{cid}", "clinicas:")
        return
    cache.limpar()


@app.middleware("http")
async def gravou_limpa_cache(request: Request, call_next):
    """Qualquer gravação de configuração/acesso limpa só o trecho afetado do cache curto."""
    resposta = await call_next(request)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.url.path.startswith("/webhooks/"):
        _invalidar_cache_da_rota(request.url.path)
    return resposta


@app.exception_handler(AgendaError)
async def erro_de_agenda(_: Request, e: AgendaError) -> JSONResponse:
    """Erros de regra viram resposta clara: {"codigo": "HORARIO_OCUPADO", "mensagem": "..."}."""
    return JSONResponse(status_code=e.status_http, content={"codigo": e.codigo, "mensagem": e.mensagem})


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(agenda.router)
app.include_router(painel.router)
app.include_router(webhooks.router)
app.include_router(admin.router)
app.include_router(configuracoes.router)
app.include_router(observacoes.router)
app.include_router(site.publico)
app.include_router(site.painel)
app.include_router(campanhas.router)
app.include_router(relatorios.router)
app.include_router(canais.router)
app.include_router(notificacoes.router)
app.include_router(tratamentos.router)
app.include_router(pergunte.router)

# Páginas públicas de apresentação e venda (funcionam também no desenvolvimento, sem o painel compilado).
servir_materiais(app)

# Um serviço só (Easypanel): se o painel compilado estiver junto, o backend também entrega as telas.
# Fica por último para não engolir as rotas da API.
servir_painel(app, Path(os.environ.get("PAINEL_DIST", "/app/frontend/dist")))
