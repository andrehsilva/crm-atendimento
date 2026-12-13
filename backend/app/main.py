"""Ponto de entrada do backend. Rode com: uv run uvicorn app.main:app --reload"""

from html import escape
import os
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from app.agenda.erros import AgendaError
from app.api import admin, agenda, auth, campanhas, canais, configuracoes, health, notificacoes, observacoes, painel, pergunte, relatorios, site, tratamentos, webhooks
from app.canais.conexao import atualizar_webhooks
from app.config import get_settings
from app.core import cache
from app.core.producao import problemas
from app.db import abrir_conn, fechar_pool
from app.eventos import distribuidor
from app.mensagens.agendador import agendador
from app.painel_web import servir_materiais, servir_painel
from app.site import dominio as dominio_site, montagem as montagem_site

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
    title="AnotaClin API", version="0.8.0", lifespan=lifespan,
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
        cache.invalidar(f"clinica:{cid}", f"clinica_base:{cid}", f"cadastros:{cid}", "clinicas:", "dominio:")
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


@app.middleware("http")
async def rotear_dominio_proprio(request: Request, call_next):
    """Issue #12: quando acessado por domínio próprio do cliente, expõe APENAS o site público da clínica."""
    host = dominio_site.extrair_host_requisicao(request)
    if dominio_site.eh_host_plataforma(host):
        return await call_next(request)

    alvo = dominio_site.resolver_por_host(request, host)
    if alvo is None:
        return site.resposta_html(montagem_site.pagina_nao_encontrada(), status=404, cache="no-store")

    caminho = request.url.path
    metodo = request.method

    if alvo["redirecionar_para"]:
        sufixo = caminho if caminho in ("/", "/robots.txt", "/sitemap.xml") else "/"
        return RedirectResponse(f"https://{alvo['redirecionar_para']}{sufixo}", status_code=301)

    slug = alvo["slug"]
    url_base = f"https://{alvo['dominio']}"

    if metodo in ("GET", "HEAD"):
        if caminho == "/":
            with abrir_conn(request) as conn:
                html = montagem_site.desenhar(conn, UUID(alvo["clinic_id"]), alvo["template"], url_base=url_base)
            return site.resposta_html(html)
        if caminho in (f"/site/{slug}", f"/site/{slug}/"):
            return RedirectResponse(f"{url_base}/", status_code=301)
        if caminho == "/robots.txt":
            return PlainTextResponse(
                f"User-agent: *\nAllow: /\nSitemap: {url_base}/sitemap.xml\n",
                headers={"Cache-Control": "public, max-age=3600"},
            )
        if caminho == "/sitemap.xml":
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<url><loc>{escape(url_base)}/</loc></url></urlset>"
            )
            return Response(xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})
        if caminho == "/.well-known/isis-domain-check":
            return JSONResponse({"ok": True, "dominio": alvo["dominio"]})
        if caminho.startswith("/site/_estatico/"):
            return await call_next(request)
        if (
            caminho == f"/site/{slug}/logo"
            or (caminho.startswith(f"/site/{slug}/equipe/") and caminho.endswith("/foto"))
            or caminho.startswith(f"/site/{slug}/galeria/")
        ):
            return await call_next(request)

    if caminho == f"/site/{slug}/widget/iniciar" and metodo == "POST":
        return await call_next(request)
    if caminho == f"/site/{slug}/widget/mensagens" and metodo in ("GET", "POST"):
        return await call_next(request)

    # Qualquer outra rota (/login, /agenda, /admin, /api/*, /webhooks/*, /site/outra-clinica, SPA) → 404 isolado
    return site.resposta_html(montagem_site.pagina_nao_encontrada(), status=404, cache="no-store")
