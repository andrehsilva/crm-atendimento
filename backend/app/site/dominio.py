"""Domínio próprio opcional exclusivo para o site da clínica (Issue #12).

Regras centrais:
- O endereço padrão da plataforma (/site/<slug>) continua sempre disponível (opção padrão).
- O domínio próprio (ex.: www.suaclinica.com.br ou suaclinica.com.br) é 100% opcional e pode
  ser configurado ou removido tanto pelo admin da clínica quanto pelo super admin.
- Quando acessado por um domínio próprio, o middleware em app/main.py serve APENAS o site
  público daquela clínica (e seus ativos/widget), bloqueando painel, login, APIs e webhooks com 404.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse
from uuid import UUID

from fastapi import Request
from psycopg import errors
from psycopg.types.json import Jsonb

from app.agenda.erros import AgendaError
from app.config import get_settings
from app.core import cache
from app.db import abrir_conn

_DOMINIO_ASCII_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_TLD_RE = re.compile(r"\.(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$")
_SUFIXOS_INTERNOS = (".local", ".internal", ".localhost")

# Sufixos compostos comuns no Brasil para distinguir raiz (@) de subdomínio (www, agenda, etc.)
_SUFIXOS_BR_DUPLOS = {
    ".com.br", ".med.br", ".odo.br", ".psi.br", ".psc.br", ".adm.br", ".adv.br",
    ".arq.br", ".bio.br", ".cnt.br", ".eng.br", ".esp.br", ".etc.br", ".eti.br",
    ".far.br", ".fnd.br", ".fot.br", ".fst.br", ".imb.br", ".ind.br", ".inf.br",
    ".jor.br", ".mat.br", ".mus.br", ".net.br", ".nom.br", ".not.br", ".ntr.br",
    ".org.br", ".ppg.br", ".pro.br", ".srv.br", ".trd.br", ".tur.br", ".vet.br",
    ".edu.br", ".gov.br",
}


def _host_de_url(url: str) -> str | None:
    if not url:
        return None
    try:
        h = (urlparse(url).hostname or "").strip().lower().rstrip(".")
        return h or None
    except ValueError:
        return None


def hosts_da_plataforma() -> set[str]:
    """Hosts pertencentes à própria plataforma (painel, API, dev e testes)."""
    s = get_settings()
    hosts = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "testserver"}
    for bruto in (s.frontend_origin, s.public_base_url, s.site_base_url):
        h = _host_de_url(bruto)
        if h:
            hosts.add(h)
            if h.startswith("www.") and "." in h[4:]:
                hosts.add(h[4:])
            elif "." in h:
                hosts.add(f"www.{h}")
    return hosts


def extrair_host_requisicao(request: Request) -> str:
    """Extrai o hostname limpo do cabeçalho Host (sem porta, em minúsculas)."""
    bruto = (request.headers.get("host") or "").strip().lower()
    if not bruto:
        return ""
    if bruto.startswith("["):
        fim = bruto.find("]")
        return bruto[1:fim] if fim != -1 else bruto
    return bruto.split(":", 1)[0].strip().rstrip(".")


def _eh_ip(texto: str) -> bool:
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


def eh_host_plataforma(host: str) -> bool:
    """Retorna True se a requisição veio para o domínio principal/interno do sistema."""
    if not host or "." not in host:
        return True
    if _eh_ip(host):
        return True
    return host in hosts_da_plataforma()


def variantes_dominio(dominio: str) -> tuple[str, str]:
    """Devolve (domínio, variante com/sem www.) para unicidade e redirecionamento 301."""
    if dominio.startswith("www.") and "." in dominio[4:]:
        return dominio, dominio[4:]
    return dominio, f"www.{dominio}"


def validar_dominio(valor: str | None) -> str | None:
    """Normaliza e valida um domínio próprio. Vazio/None = usar apenas o endereço padrão."""
    if valor is None:
        return None
    limpo = valor.strip().lower()
    if not limpo:
        return None

    # Aceita que o usuário cole "https://www.clinica.com.br/" e extrai só o domínio
    if limpo.startswith(("http://", "https://")):
        limpo = re.sub(r"^https?://", "", limpo, count=1)
    if limpo.endswith("/"):
        limpo = limpo.rstrip("/")

    if any(sep in limpo for sep in ("/", "?", "#", "@", " ", "\t")):
        raise AgendaError(
            "DADOS_INVALIDOS",
            "Informe apenas o domínio (ex.: www.suaclinica.com.br), sem caminhos ou barras.",
        )
    if ":" in limpo:
        raise AgendaError("DADOS_INVALIDOS", "Informe o domínio sem porta (ex.: www.suaclinica.com.br).")

    limpo = limpo.rstrip(".")
    try:
        ascii_dom = limpo.encode("idna").decode("ascii").lower()
    except UnicodeError as e:
        raise AgendaError("DADOS_INVALIDOS", "Domínio inválido. Confira a grafia (ex.: www.suaclinica.com.br).") from e

    if len(ascii_dom) > 253 or "." not in ascii_dom or _eh_ip(ascii_dom):
        raise AgendaError("DADOS_INVALIDOS", "Informe um domínio válido (ex.: www.suaclinica.com.br).")
    if not _DOMINIO_ASCII_RE.match(ascii_dom) or not _TLD_RE.search(ascii_dom):
        raise AgendaError("DADOS_INVALIDOS", "Formato de domínio inválido (ex.: www.suaclinica.com.br).")
    if ascii_dom.endswith(_SUFIXOS_INTERNOS):
        raise AgendaError("DADOS_INVALIDOS", "Domínios locais/internos não podem ser usados no site público.")
    if ascii_dom in hosts_da_plataforma():
        raise AgendaError("DADOS_INVALIDOS", "Este é o domínio da própria plataforma. Informe o domínio exclusivo da clínica.")

    return ascii_dom


def obter_dominio(conn, clinic_id: UUID) -> str | None:
    r = conn.execute(
        "select lower(nullif(trim(secoes->>'dominio_proprio'), '')) from clinic_sites where clinic_id = %s",
        (clinic_id,),
    ).fetchone()
    return r[0] if r and r[0] else None


def salvar_dominio(conn, clinic_id: UUID, valor: str | None) -> str | None:
    """Salva ou remove (None) o domínio próprio da clínica, garantindo unicidade."""
    dom = validar_dominio(valor)
    if dom:
        d1, d2 = variantes_dominio(dom)
        em_uso = conn.execute(
            """select clinic_id from clinic_sites
               where clinic_id <> %s
                 and lower(coalesce(secoes->>'dominio_proprio', '')) in (%s, %s)
               limit 1""",
            (clinic_id, d1, d2),
        ).fetchone()
        if em_uso:
            raise AgendaError("DADOS_INVALIDOS", "Este domínio já está vinculado a outra clínica.")

    atual_row = conn.execute("select secoes from clinic_sites where clinic_id = %s", (clinic_id,)).fetchone()
    secoes = dict(atual_row[0] or {}) if atual_row else {}
    if dom:
        secoes["dominio_proprio"] = dom
    else:
        secoes.pop("dominio_proprio", None)

    try:
        conn.execute(
            """insert into clinic_sites (clinic_id, secoes) values (%s, %s)
               on conflict (clinic_id) do update set secoes = excluded.secoes, updated_at = now()""",
            (clinic_id, Jsonb(secoes)),
        )
    except errors.UniqueViolation as e:
        raise AgendaError("DADOS_INVALIDOS", "Este domínio já está vinculado a outra clínica.") from e

    cache.invalidar("dominio:", f"clinica:{clinic_id}", "clinicas:")
    return dom


def _alvo_plataforma() -> str:
    s = get_settings()
    for bruto in (s.public_base_url, s.frontend_origin, s.site_base_url):
        h = _host_de_url(bruto)
        if h and h not in ("localhost", "127.0.0.1", "::1", "0.0.0.0") and not _eh_ip(h):
            return h
    return _host_de_url(s.frontend_origin) or "seu-servidor.com.br"


def _resolver_ips(host: str) -> list[str]:
    if not host or "." not in host or host == "seu-servidor.com.br":
        return []
    try:
        infos = socket.getaddrinfo(host, None, family=socket.AF_INET)
    except OSError:
        return []
    ips = sorted({info[4][0] for info in infos if info[4] and info[4][0]})
    return [ip for ip in ips if not ip.startswith("127.")]


def _classificar_subdominio(dominio: str) -> tuple[bool, str]:
    """Devolve (eh_subdominio, nome_registro_dns) — ex.: ('www.clinica.com.br') -> (True, 'www'), ('clinica.com.br') -> (False, '@')."""
    partes = dominio.split(".")
    tem_sufixo_duplo = any(dominio.endswith(suf) for suf in _SUFIXOS_BR_DUPLOS)
    partes_raiz = 3 if tem_sufixo_duplo else 2
    if len(partes) > partes_raiz:
        return True, ".".join(partes[:-partes_raiz])
    return False, "@"


def instrucoes_dns(dominio: str | None = None) -> dict:
    """Retorna os dados de apontamento DNS (CNAME e/ou A) para exibir no painel."""
    alvo = _alvo_plataforma()
    ips_srv = cache.memo(f"dns_plataforma:{alvo}", 300.0, lambda: _resolver_ips(alvo))
    ip_principal = ips_srv[0] if ips_srv else None

    if not dominio:
        return {
            "alvo_cname": alvo,
            "ip_servidor": ip_principal,
            "ips_servidor": ips_srv,
            "eh_subdominio": True,
            "registro_recomendado": "CNAME",
            "nome_registro": "www",
            "valor_recomendado": alvo,
        }

    eh_sub, nome_reg = _classificar_subdominio(dominio)
    tipo = "CNAME" if eh_sub else "A"
    valor = alvo if eh_sub else (ip_principal or alvo)
    return {
        "alvo_cname": alvo,
        "ip_servidor": ip_principal,
        "ips_servidor": ips_srv,
        "eh_subdominio": eh_sub,
        "registro_recomendado": tipo,
        "nome_registro": nome_reg,
        "valor_recomendado": valor,
    }


def verificar_dns(dominio: str | None) -> dict:
    """Consulta o DNS público ao vivo para checar se o domínio já aponta para a plataforma."""
    dom = validar_dominio(dominio)
    if not dom:
        raise AgendaError("DADOS_INVALIDOS", "Nenhum domínio personalizado configurado para verificar.")

    inst = instrucoes_dns(dom)
    ips_dom = _resolver_ips(dom)
    ips_srv = set(inst["ips_servidor"])

    if not ips_dom:
        return {
            "dominio": dom,
            "resolvido": False,
            "apontado": False,
            "ips_encontrados": [],
            "instrucoes": inst,
            "mensagem": (
                f"Ainda não encontramos apontamento DNS para {dom}. "
                f"Crie o registro {inst['registro_recomendado']} ({inst['nome_registro']} → {inst['valor_recomendado']}) "
                "no seu provedor de domínio e aguarde alguns minutos."
            ),
        }

    if ips_srv:
        apontado = bool(set(ips_dom) & ips_srv)
        if apontado:
            msg = f"DNS apontado corretamente ({', '.join(ips_dom)})."
        else:
            msg = (
                f"O domínio {dom} está respondendo em {', '.join(ips_dom)}, "
                f"mas o servidor da plataforma responde em {', '.join(sorted(ips_srv))}. "
                "Ajuste o apontamento DNS ou aguarde a propagação."
            )
    else:
        # Ambiente local de desenvolvimento (alvo localhost sem IP público): informa resolução DNS encontrada
        apontado = True
        msg = f"Domínio resolve para {', '.join(ips_dom)} (ambiente local sem IP público de comparação)."

    return {
        "dominio": dom,
        "resolvido": True,
        "apontado": apontado,
        "ips_encontrados": ips_dom,
        "instrucoes": inst,
        "mensagem": msg,
    }


def resolver_por_host(request: Request, host: str) -> dict | None:
    """Resolve um Host externo para o site publicado da clínica (com cache curto de 60s)."""
    limpo = host.strip().lower().rstrip(".")
    if not limpo or eh_host_plataforma(limpo):
        return None

    def _buscar() -> dict | None:
        d1, d2 = variantes_dominio(limpo)
        with abrir_conn(request) as conn:
            r = conn.execute(
                """select c.id, c.slug, s.template, lower(s.secoes->>'dominio_proprio') as dominio
                   from clinic_sites s
                   join clinics c on c.id = s.clinic_id
                   where c.status = 'ativa'
                     and s.publicado
                     and lower(coalesce(s.secoes->>'dominio_proprio', '')) in (%s, %s)
                   limit 1""",
                (d1, d2),
            ).fetchone()
        if not r:
            return None
        dom_salvo = r[3]
        return {
            "clinic_id": str(r[0]),
            "slug": r[1],
            "template": r[2],
            "dominio": dom_salvo,
            "redirecionar_para": None if dom_salvo == limpo else dom_salvo,
        }

    return cache.memo(f"dominio:{limpo}", 60.0, _buscar)


def dominio_permitido_tls(conn, dominio: str | None) -> bool:
    """Usado pelo endpoint interno de On-Demand TLS (ex.: Caddy) para autorizar emissão de certificado."""
    try:
        dom = validar_dominio(dominio)
    except AgendaError:
        return False
    if not dom:
        return False
    d1, d2 = variantes_dominio(dom)
    r = conn.execute(
        """select 1
           from clinic_sites s
           join clinics c on c.id = s.clinic_id
           where c.status = 'ativa'
             and s.publicado
             and lower(coalesce(s.secoes->>'dominio_proprio', '')) in (%s, %s)
           limit 1""",
        (d1, d2),
    ).fetchone()
    return r is not None
