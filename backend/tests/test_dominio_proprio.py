"""Issue #12 — domínio próprio opcional exclusivo para o site da clínica (DNS particular + isolamento estrito)."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.agenda.erros import AgendaError
from app.auth import acesso as mod_acesso
from app.auth.acesso import Usuario
from app.db import get_conn
from app.main import app
from app.site import dominio as D, montagem
from tests.test_site_modelos import _dados_exemplo


def test_validar_dominio_normaliza_e_recusa_invalidos_ou_plataforma(monkeypatch):
    monkeypatch.setattr(
        D,
        "get_settings",
        lambda: SimpleNamespace(
            frontend_origin="https://temhorario.sacadaweb.com.br",
            public_base_url="https://temhorario.sacadaweb.com.br",
            site_base_url="https://temhorario.sacadaweb.com.br/site",
        ),
    )

    # Vazio/None = manter apenas o endereço padrão
    assert D.validar_dominio(None) is None
    assert D.validar_dominio("   ") is None

    # Normalização de protocolo, maiúsculas, barra final e acento (IDNA)
    assert D.validar_dominio("https://WWW.ClinicaRodrigues.com.br/") == "www.clinicarodrigues.com.br"
    assert D.validar_dominio("http://clinicarodrigues.odo.br") == "clinicarodrigues.odo.br"
    assert D.validar_dominio("clínica.com.br") == "xn--clnica-4va.com.br"

    # Recusa caminhos, portas, IPs, localhost e o próprio domínio da plataforma
    for invalido in (
        "clinica.com.br/login",
        "clinica.com.br:8000",
        "192.168.0.10",
        "localhost",
        "meuservidor.local",
        "semponto",
        "temhorario.sacadaweb.com.br",
        "www.temhorario.sacadaweb.com.br",
    ):
        with pytest.raises(AgendaError) as exc:
            D.validar_dominio(invalido)
        assert exc.value.codigo == "DADOS_INVALIDOS"


def test_salvar_dominio_garante_unicidade_preserva_secoes_e_volta_ao_padrao():
    cid_a, cid_b = uuid4(), uuid4()
    banco_secoes: dict[UUID, dict] = {
        cid_a: {"widget_agendamento": True, "equipe_no_topo": True},
        cid_b: {"widget_agendamento": False},
    }

    class ConnMemoria:
        def __init__(self):
            self._row = None

        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            if "select clinic_id from clinic_sites where clinic_id <>" in s:
                alvo_cid, d1, d2 = params
                achado = None
                for k, sec in banco_secoes.items():
                    if k != alvo_cid and (sec.get("dominio_proprio") or "").lower() in (d1, d2):
                        achado = (k,)
                        break
                self._row = achado
            elif "select secoes from clinic_sites where clinic_id =" in s:
                sec = banco_secoes.get(params[0])
                self._row = (sec,) if sec is not None else None
            elif "insert into clinic_sites (clinic_id, secoes)" in s:
                banco_secoes[params[0]] = dict(params[1].obj)
                self._row = None
            return self

        def fetchone(self):
            return self._row

    conn = ConnMemoria()

    # Clínica A cadastra domínio raiz
    salvo = D.salvar_dominio(conn, cid_a, "https://ClinicaRodrigues.com.br/")
    assert salvo == "clinicarodrigues.com.br"
    assert banco_secoes[cid_a]["widget_agendamento"] is True
    assert banco_secoes[cid_a]["dominio_proprio"] == "clinicarodrigues.com.br"

    # Clínica B não pode usar nem o mesmo domínio nem a variante com www.
    for tentativa in ("clinicarodrigues.com.br", "www.clinicarodrigues.com.br"):
        with pytest.raises(AgendaError) as exc:
            D.salvar_dominio(conn, cid_b, tentativa)
        assert "outra clínica" in exc.value.mensagem

    # Clínica A volta para o endereço padrão (remove domínio próprio sem perder o restante de secoes)
    assert D.salvar_dominio(conn, cid_a, None) is None
    assert "dominio_proprio" not in banco_secoes[cid_a]
    assert banco_secoes[cid_a]["widget_agendamento"] is True

    # Agora o domínio ficou livre para a Clínica B
    assert D.salvar_dominio(conn, cid_b, "www.clinicarodrigues.com.br") == "www.clinicarodrigues.com.br"


def test_instrucoes_e_verificacao_dns_subdominio_vs_raiz(monkeypatch):
    monkeypatch.setattr(
        D,
        "get_settings",
        lambda: SimpleNamespace(
            frontend_origin="https://temhorario.sacadaweb.com.br",
            public_base_url="https://temhorario.sacadaweb.com.br",
            site_base_url="https://temhorario.sacadaweb.com.br/site",
        ),
    )
    monkeypatch.setattr(
        D,
        "_resolver_ips",
        lambda host: {
            "temhorario.sacadaweb.com.br": ["203.0.113.50"],
            "www.clinicarodrigues.odo.br": ["203.0.113.50"],
            "clinicarodrigues.odo.br": ["198.51.100.99"],
        }.get(host, []),
    )

    monkeypatch.setattr(D, "_sondar_dominio_http", lambda dom, ips: (False, False))

    inst_sub = D.instrucoes_dns("www.clinicarodrigues.odo.br")
    assert inst_sub["eh_subdominio"] is True
    assert inst_sub["registro_recomendado"] == "CNAME"
    assert inst_sub["nome_registro"] == "www"
    assert inst_sub["valor_recomendado"] == "temhorario.sacadaweb.com.br"

    inst_raiz = D.instrucoes_dns("clinicarodrigues.odo.br")
    assert inst_raiz["eh_subdominio"] is False
    assert inst_raiz["registro_recomendado"] == "A"
    assert inst_raiz["nome_registro"] == "@"
    assert inst_raiz["valor_recomendado"] == "203.0.113.50"

    ok = D.verificar_dns("www.clinicarodrigues.odo.br")
    assert ok["resolvido"] is True and ok["apontado"] is True

    pendente = D.verificar_dns("clinicarodrigues.odo.br")
    assert pendente["resolvido"] is True and pendente["apontado"] is False
    assert "198.51.100.99" in pendente["mensagem"]

    sem_dns = D.verificar_dns("ainda-nao-existe.com.br")
    assert sem_dns["resolvido"] is False and sem_dns["apontado"] is False


def test_cloudflare_proxy_e_duckdns_usam_ip_real_da_vps_e_checagem_http(monkeypatch):
    monkeypatch.setattr(
        D,
        "get_settings",
        lambda: SimpleNamespace(
            frontend_origin="https://temhorario.sacadaweb.com.br",
            public_base_url="https://temhorario.sacadaweb.com.br",
            site_base_url="https://temhorario.sacadaweb.com.br/site",
            site_dns_alvo="",
            site_dns_ip="",
        ),
    )
    monkeypatch.setattr(
        D,
        "_resolver_ips",
        lambda host: {
            "temhorario.sacadaweb.com.br": ["104.21.94.165", "172.67.138.21"],
            "paulagarbellini.duckdns.org": ["177.52.83.84"],
        }.get(host, []),
    )
    monkeypatch.setattr(D, "_descobrir_ip_publico_vps", lambda: "185.199.108.40")
    monkeypatch.setattr(D, "_sondar_dominio_http", lambda dom, ips: (False, False))

    inst = D.instrucoes_dns("paulagarbellini.duckdns.org")
    assert inst["cloudflare_proxy"] is True
    assert inst["alvo_cname"] is None
    assert inst["eh_ddns"] is True
    assert inst["registro_recomendado"] == "A"
    assert inst["ip_servidor"] == "185.199.108.40"
    assert "104.21.94.165" not in inst["ips_servidor"]

    # Antes de apontar para o IP da VPS: avisa o IP real da VPS (nunca o IP da Cloudflare)
    res_pendente = D.verificar_dns("paulagarbellini.duckdns.org")
    assert res_pendente["apontado"] is False
    assert "185.199.108.40" in res_pendente["mensagem"]
    assert "104.21.94.165" not in res_pendente["mensagem"]

    # Quando /.well-known/isis-domain-check já responde no nosso servidor via HTTPS
    monkeypatch.setattr(D, "_sondar_dominio_http", lambda dom, ips: (True, True))
    res_ok = D.verificar_dns("paulagarbellini.duckdns.org")
    assert res_ok["apontado"] is True and res_ok["https_ativo"] is True


def test_isolamento_estrito_host_proprio_serve_apenas_o_site_e_mantem_padrao(monkeypatch):
    cid = uuid4()

    class ConnRoteamento:
        def __init__(self):
            self._row = None

        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            if "from clinic_sites s join clinics c on c.id = s.clinic_id" in s and "dominio_proprio" in s:
                candidatos = set(params)
                if candidatos & {"clinicarodrigues.com.br", "www.clinicarodrigues.com.br"}:
                    self._row = (cid, "rodrigues", "moderno", "clinicarodrigues.com.br") if "select c.id" in s else (1,)
                else:
                    self._row = None
            elif "where c.slug = %s and c.status = 'ativa' and s.publicado" in s:
                self._row = (cid, "moderno") if params[0] == "rodrigues" else None
            elif "from clinic_logos" in s:
                if params[0] == "rodrigues":
                    self._row = ("image/png", b"\x89PNG\r\n\x1a\nfake")
                else:
                    self._row = None
            else:
                self._row = None
            return self

        def fetchone(self):
            return self._row

    def desenhar_falso(conn, clinic_id, layout, previa=False, cor=None, widget=None, url_base=None):
        d = {
            **_dados_exemplo(),
            "slug": "rodrigues",
            "em_dominio_proprio": bool(url_base),
            "url": url_base.rstrip("/") if url_base else "http://localhost:5173/site/rodrigues",
            "widget_ativo": True,
            "widget_base": "/site/rodrigues/widget",
        }
        return montagem._env.get_template("moderno.html").render(s=d, json_ld=montagem._json_ld(d), previa=previa)

    monkeypatch.setattr(montagem, "desenhar", desenhar_falso)
    app.dependency_overrides[get_conn] = lambda: ConnRoteamento()
    try:
        client = TestClient(app)

        # 1. No domínio da plataforma, tanto o sistema (/health) quanto o endereço padrão (/site/rodrigues) funcionam
        r_health = client.get("/health")
        assert r_health.status_code == 200
        r_padrao = client.get("/site/rodrigues")
        assert r_padrao.status_code == 200
        assert '<link rel="canonical" href="http://localhost:5173/site/rodrigues">' in r_padrao.text
        assert "Área da clínica" in r_padrao.text

        # 2. No domínio próprio do cliente, GET / entrega direto o site com canonical no domínio próprio e sem link para o painel
        h_cli = {"host": "clinicarodrigues.com.br"}
        r_raiz = client.get("/", headers=h_cli)
        assert r_raiz.status_code == 200
        assert '<link rel="canonical" href="https://clinicarodrigues.com.br">' in r_raiz.text
        assert "Clínica Rodrigues" in r_raiz.text
        assert "Área da clínica" not in r_raiz.text

        # 3. Variante www. redireciona 301 para o domínio canônico salvo pela clínica
        r_www = client.get("/", headers={"host": "www.clinicarodrigues.com.br"}, follow_redirects=False)
        assert r_www.status_code == 301
        assert r_www.headers["location"] == "https://clinicarodrigues.com.br/"

        # 4. /site/rodrigues dentro do domínio próprio redireciona 301 para /
        r_dup = client.get("/site/rodrigues", headers=h_cli, follow_redirects=False)
        assert r_dup.status_code == 301
        assert r_dup.headers["location"] == "https://clinicarodrigues.com.br/"

        # 5. Recursos públicos permitidos exclusivamente para essa clínica e estáticos do site
        assert client.get("/robots.txt", headers=h_cli).status_code == 200
        r_sm = client.get("/sitemap.xml", headers=h_cli)
        assert r_sm.status_code == 200 and "https://clinicarodrigues.com.br/" in r_sm.text
        assert client.get("/.well-known/isis-domain-check", headers=h_cli).json()["ok"] is True
        assert client.get("/site/_estatico/js/widget.js", headers=h_cli).status_code == 200
        assert client.get("/site/rodrigues/logo", headers=h_cli).status_code == 200

        # 6. BLOQUEIO ESTRITO (404): painel, login, admin, APIs, webhooks, materiais e outras clínicas NUNCA abrem no domínio do cliente
        for rota_proibida in (
            "/login",
            "/agenda",
            "/conversas",
            "/pacientes",
            "/configuracoes",
            "/admin",
            "/health",
            "/apresentacao",
            "/venda",
            "/vendas",
            "/api/auth/me",
            "/api/clinics",
            "/api/admin/clinicas",
            "/site/sitemap.xml",
            "/site/outra-clinica",
            "/site/outra-clinica/logo",
        ):
            resp = client.get(rota_proibida, headers=h_cli, follow_redirects=False)
            assert resp.status_code == 404, f"Rota {rota_proibida} deveria estar bloqueada com 404 no domínio próprio"

        assert client.post("/webhooks/waha", json={}, headers=h_cli).status_code == 404
        assert client.post("/site/outra-clinica/widget/iniciar", json={"nome": "Ana Maria", "telefone": "11999998888"}, headers=h_cli).status_code == 404

        # 7. Domínio externo desconhecido recebe 404 em tudo
        assert client.get("/", headers={"host": "dominio-inexistente.com.br"}).status_code == 404
        assert client.get("/login", headers={"host": "dominio-inexistente.com.br"}).status_code == 404

        # 8. Endpoint interno de On-Demand TLS (Caddy)
        assert client.get("/site/_interno/dominio-permitido?domain=clinicarodrigues.com.br").status_code == 200
        assert client.get("/site/_interno/dominio-permitido?domain=www.clinicarodrigues.com.br").status_code == 200
        assert client.get("/site/_interno/dominio-permitido?domain=nao-existe.com.br").status_code == 404
    finally:
        app.dependency_overrides.pop(get_conn, None)


def test_permissoes_painel_clinica_e_super_admin(monkeypatch):
    cid, outra_cid = uuid4(), uuid4()
    auditorias: list[tuple] = []
    estado_memoria: dict[str, str | None] = {"dominio": None}

    class ConnPainel:
        def __init__(self):
            self._row = None

        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            if "select 1 from clinics where id =" in s:
                self._row = (1,) if params[0] == cid else None
            elif "select c.slug, coalesce(s.publicado, false)" in s:
                self._row = ("rodrigues", True, estado_memoria["dominio"])
            elif "select lower(nullif(trim(secoes->>'dominio_proprio'), ''))" in s:
                self._row = (estado_memoria["dominio"],)
            elif "select clinic_id from clinic_sites where clinic_id <>" in s:
                self._row = None
            elif "select secoes from clinic_sites where clinic_id =" in s:
                sec = {"dominio_proprio": estado_memoria["dominio"]} if estado_memoria["dominio"] else {}
                self._row = (sec,)
            elif "insert into clinic_sites (clinic_id, secoes)" in s:
                estado_memoria["dominio"] = params[1].obj.get("dominio_proprio")
                self._row = None
            elif "insert into admin_audit" in s:
                auditorias.append((params[2], params[1], params[3].obj))
                self._row = None
            return self

        def fetchone(self):
            return self._row

    monkeypatch.setattr(
        "app.api.site.estado",
        lambda conn, clinic_id: {
            "template": "moderno",
            "publicado": True,
            "url": f"https://{estado_memoria['dominio']}" if estado_memoria["dominio"] else "http://localhost:5173/site/rodrigues",
            "url_padrao": "http://localhost:5173/site/rodrigues",
            "dominio_proprio": estado_memoria["dominio"],
            "dns": D.instrucoes_dns(estado_memoria["dominio"]),
            "widget_agendamento": False,
            "cores": {},
            "cor_clinica": "#1e40af",
            "pode_publicar": True,
            "layouts": [],
        },
    )
    monkeypatch.setattr(D, "_resolver_ips", lambda host: ["203.0.113.10"])
    monkeypatch.setattr(D, "_sondar_dominio_http", lambda dom, ips: (False, False))

    usuario_atual: dict[str, Usuario] = {}

    def obter_usuario_falso(request, response, conn=None, pode_renovar=True):
        return usuario_atual["u"]

    monkeypatch.setattr(mod_acesso, "obter_usuario", obter_usuario_falso)
    app.dependency_overrides[get_conn] = lambda: ConnPainel()
    try:
        client = TestClient(app)

        # Recepção não pode alterar nem verificar domínio (403)
        usuario_atual["u"] = Usuario(id=uuid4(), email="rec@clinica.com", nome="Recepção", super_admin=False, trocar_senha=False, clinicas={cid: "reception"})
        assert client.put(f"/api/clinics/{cid}/site/dominio", json={"dominio": "www.clinica.com.br"}).status_code == 403
        assert client.get(f"/api/clinics/{cid}/site/dominio/verificar").status_code == 403
        assert client.put(f"/api/admin/clinicas/{cid}/dominio-site", json={"dominio": "www.clinica.com.br"}).status_code == 403

        # Admin de outra clínica não tem acesso (403)
        usuario_atual["u"] = Usuario(id=uuid4(), email="outro@clinica.com", nome="Outro", super_admin=False, trocar_senha=False, clinicas={outra_cid: "clinic_admin"})
        assert client.put(f"/api/clinics/{cid}/site/dominio", json={"dominio": "www.clinica.com.br"}).status_code == 403

        # Admin da própria clínica cadastra domínio próprio, verifica DNS e volta ao endereço padrão
        usuario_atual["u"] = Usuario(id=uuid4(), email="adm@clinica.com", nome="Admin", super_admin=False, trocar_senha=False, clinicas={cid: "clinic_admin"})
        r_set = client.put(f"/api/clinics/{cid}/site/dominio", json={"dominio": "https://www.clinica.com.br/"})
        assert r_set.status_code == 200
        assert r_set.json()["dominio_proprio"] == "www.clinica.com.br"
        assert r_set.json()["url"] == "https://www.clinica.com.br"
        assert r_set.json()["url_padrao"] == "http://localhost:5173/site/rodrigues"

        r_ver = client.get(f"/api/clinics/{cid}/site/dominio/verificar")
        assert r_ver.status_code == 200 and r_ver.json()["dominio"] == "www.clinica.com.br"

        r_padrao = client.put(f"/api/clinics/{cid}/site/dominio", json={"dominio": None})
        assert r_padrao.status_code == 200
        assert r_padrao.json()["dominio_proprio"] is None
        assert r_padrao.json()["url"] == "http://localhost:5173/site/rodrigues"

        # Super Admin cadastra/verifica/remove pelo Admin Geral (com auditoria)
        usuario_atual["u"] = Usuario(id=uuid4(), email="super@isis.com", nome="Super", super_admin=True, trocar_senha=False, clinicas={})
        r_adm = client.put(f"/api/admin/clinicas/{cid}/dominio-site", json={"dominio": "clinicarodrigues.com.br"})
        assert r_adm.status_code == 200
        assert r_adm.json()["dominio_proprio"] == "clinicarodrigues.com.br"
        assert auditorias and auditorias[-1][0] == "alterar_dominio_site"
        assert auditorias[-1][2] == {"anterior": None, "novo": "clinicarodrigues.com.br"}

        r_adm_ver = client.get(f"/api/admin/clinicas/{cid}/dominio-site/verificar")
        assert r_adm_ver.status_code == 200 and r_adm_ver.json()["dominio"] == "clinicarodrigues.com.br"
    finally:
        app.dependency_overrides.pop(get_conn, None)
