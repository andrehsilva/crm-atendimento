"""Issue #11 — widget opcional de agendamento no site da clínica (identificação obrigatória + modo público seguro)."""

import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.agenda.erros import AgendaError
from app.agent.ferramentas import Sessao, criar_ferramentas
from app.main import app
from app.site import montagem, widget as W
from tests.test_site_modelos import _dados_exemplo

TZ = ZoneInfo("America/Sao_Paulo")


@pytest.fixture(autouse=True)
def _limpar_rate_limit():
    W.limpar_limitador()
    yield
    W.limpar_limitador()


def test_validar_nome_completo_obriga_nome_e_sobrenome():
    with pytest.raises(AgendaError) as e1:
        W.validar_nome_completo("Maria")
    assert e1.value.codigo == "DADOS_INVALIDOS"

    with pytest.raises(AgendaError):
        W.validar_nome_completo("A B")

    assert W.validar_nome_completo("  Maria   Silva  ") == "Maria Silva"


def test_token_hmac_recusa_adulteracao_outra_clinica_e_expiracao():
    cid = uuid4()
    tok = W.assinar_token({"cid": str(cid), "pid": str(uuid4()), "cvid": str(uuid4()), "desde": 1000.0, "exp": int(time.time()) + 300})
    lido = W.ler_token(tok, cid)
    assert lido["cid"] == str(cid)

    # Outra clínica -> 401 NAO_AUTORIZADO
    with pytest.raises(AgendaError) as exc_cid:
        W.ler_token(tok, uuid4())
    assert exc_cid.value.status_http == 401

    # Assinatura adulterada -> 401
    with pytest.raises(AgendaError):
        W.ler_token(tok[:-2] + "XX", cid)

    # Expirado -> 401
    expirado = W.assinar_token({"cid": str(cid), "pid": str(uuid4()), "cvid": str(uuid4()), "desde": 1000.0, "exp": int(time.time()) - 5})
    with pytest.raises(AgendaError):
        W.ler_token(expirado, cid)


def test_limitador_de_ip_bloqueia_excesso():
    for _ in range(3):
        W.verificar_limite_ip("203.0.113.9", "teste", maximo=3, janela_s=60)
    with pytest.raises(AgendaError) as exc:
        W.verificar_limite_ip("203.0.113.9", "teste", maximo=3, janela_s=60)
    assert exc.value.codigo == "LIMITE_EXCEDIDO" and exc.value.status_http == 429


def test_modo_publico_restringe_ferramentas_sensiveis_de_outros_pacientes():
    sessao_whatsapp = Sessao(
        conn=object(),  # type: ignore[arg-type]
        clinica={"id": uuid4(), "tz": TZ},
        paciente={"id": uuid4(), "phone": "+5511999998888"},
        conversa={"id": uuid4(), "channel": "whatsapp"},
        agora=datetime.now(TZ),
    )
    nomes_wpp = {f.__name__ for f in criar_ferramentas(sessao_whatsapp)}
    assert {"minhas_consultas", "preparar_remarcacao", "preparar_cancelamento"} <= nomes_wpp

    sessao_widget = Sessao(
        conn=object(),  # type: ignore[arg-type]
        clinica={"id": uuid4(), "tz": TZ},
        paciente={"id": uuid4(), "phone": "+5511999998888", "_widget_publico": True},
        conversa={"id": uuid4(), "channel": "web", "_widget_publico": True},
        agora=datetime.now(TZ),
    )
    nomes_wgt = {f.__name__ for f in criar_ferramentas(sessao_widget)}
    assert "preparar_agendamento" in nomes_wgt and "horarios_livres" in nomes_wgt and "confirmar_acao" in nomes_wgt
    assert "minhas_consultas" not in nomes_wgt
    assert "preparar_remarcacao" not in nomes_wgt
    assert "preparar_cancelamento" not in nomes_wgt


def test_iniciar_e_enviar_nao_vaza_historico_anterior(monkeypatch):
    cid, pid, cvid = uuid4(), uuid4(), uuid4()
    agora = datetime(2026, 11, 29, 21, 0, tzinfo=UTC)
    antiga = agora - timedelta(hours=2)

    mensagens_gravadas = [
        {"id": uuid4(), "direction": "in", "author": "paciente", "content": "Mensagem secreta antiga", "created_at": antiga},
    ]

    class CursorFalso:
        def __init__(self):
            self._rows = []
            self._one = None

        def execute(self, sql, params=None):
            s = " ".join(sql.lower().split())
            if "from messages" in s and "created_at >=" in s:
                corte = params[1]
                self._rows = [m for m in mensagens_gravadas if m["created_at"] >= corte]
            elif "select * from patients" in s:
                self._one = {"id": pid, "clinic_id": cid, "name": "Paciente Antigo", "phone": "+5511988887777"}
            elif "select * from conversations" in s:
                self._one = {"id": cvid, "clinic_id": cid, "patient_id": pid, "channel": "web", "status": "ativa"}
            return self

        def fetchall(self):
            return self._rows

        def fetchone(self):
            return self._one

    class ConnFalsa:
        def execute(self, sql, params=None):
            s = " ".join(sql.lower().split())
            if "clock_timestamp()" in s:
                self._one = (agora,)
            elif "select status from conversations" in s:
                self._one = ("ativa",)
            return self

        def fetchone(self):
            return self._one

        def cursor(self, **_):
            return CursorFalso()

    monkeypatch.setattr(W.servico, "carregar_clinica", lambda conn, id_: {"id": cid, "name": "Clínica X", "tz": TZ, "settings": {"nome_assistente": "Ísis"}})
    monkeypatch.setattr(W.servico, "obter_ou_criar_paciente", lambda conn, id_, tel, nome, origem: {"id": pid, "phone": tel, "name": "Paciente Antigo"})
    monkeypatch.setattr(W.chat, "_conversa", lambda conn, id_, p_id, canal: {"id": cvid, "status": "ativa", "channel": "web"})

    capturado: dict = {}

    def processar_falso(conn, clinica, paciente, conversa, texto):
        capturado["paciente"] = paciente
        capturado["conversa"] = conversa
        mensagens_gravadas.append({"id": uuid4(), "direction": "in", "author": "paciente", "content": texto, "created_at": agora + timedelta(seconds=1)})
        mensagens_gravadas.append({"id": uuid4(), "direction": "out", "author": "isis", "content": "Temos quinta às 14h!", "created_at": agora + timedelta(seconds=2)})
        return []

    monkeypatch.setattr(W.chat, "processar", processar_falso)

    conn = ConnFalsa()
    inicio = W.iniciar_sessao(conn, cid, "Maria Souza", "(11) 98888-7777")
    assert inicio["primeiro_nome"] == "Maria"
    assert inicio["mensagens"] == []

    resp = W.enviar_mensagem(conn, cid, inicio["token"], "Quero agendar limpeza")
    conteudos = [m["content"] for m in resp["mensagens"]]
    assert "Mensagem secreta antiga" not in conteudos
    assert conteudos == ["Quero agendar limpeza", "Temos quinta às 14h!"]
    assert capturado["paciente"]["_widget_publico"] is True
    assert capturado["paciente"]["_nome_informado"] == "Maria Souza"
    assert capturado["conversa"]["_widget_publico"] is True


def test_template_renderiza_widget_somente_quando_ativo_e_serve_script():
    d_off = {**_dados_exemplo(), "widget_ativo": False, "widget_base": "/site/rodrigues/widget"}
    html_off = montagem._env.get_template("moderno.html").render(s=d_off, json_ld=montagem._json_ld(d_off), previa=False)
    assert "data-widget-agendamento" not in html_off
    assert "widget.js" not in html_off

    d_on = {**_dados_exemplo(), "widget_ativo": True, "widget_base": "/site/rodrigues/widget"}
    html_on = montagem._env.get_template("moderno.html").render(s=d_on, json_ld=montagem._json_ld(d_on), previa=False)
    assert "data-widget-agendamento" in html_on
    assert "Agendar pelo site" in html_on
    assert "Seu nome completo *" in html_on
    assert "Seu WhatsApp com DDD *" in html_on
    assert '<script src="/site/_estatico/js/widget.js" defer></script>' in html_on

    anon = TestClient(app)
    r_js = anon.get("/site/_estatico/js/widget.js")
    assert r_js.status_code == 200 and "data-widget-agendamento" in r_js.text
    assert "connect-src 'self'" in montagem.CSP
