"""Testes de regressão para listagem de pacientes, unificação de conversas (WhatsApp + web) e integridade de imports."""

from __future__ import annotations

import builtins
from datetime import UTC, datetime, timedelta
from pathlib import Path
import symtable
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.agenda import servico
from app.auth import acesso as mod_acesso
from app.auth.acesso import Usuario
from app.db import get_conn
from app.main import app
from app.painel import chat

TZ = ZoneInfo("America/Sao_Paulo")


def test_nenhum_modulo_backend_tem_nome_global_indefinido():
    """Garante que nenhum arquivo em app/ referencie módulos/funções não importados (evita NameError em runtime)."""
    raiz = Path(__file__).resolve().parents[1] / "app"
    nativos = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__annotations__"}
    erros: list[str] = []

    for arq in sorted(raiz.rglob("*.py")):
        st = symtable.symtable(arq.read_text(encoding="utf-8"), str(arq), "exec")
        topo = {s.get_name() for s in st.get_symbols() if s.is_local() or s.is_imported()} | nativos
        pilha = list(st.get_children())
        while pilha:
            atual = pilha.pop()
            pilha.extend(atual.get_children())
            for s in atual.get_symbols():
                if s.is_global() and not s.is_assigned() and s.get_name() not in topo:
                    erros.append(f"{arq.relative_to(raiz)}:{atual.get_lineno()} ({atual.get_name()}): {s.get_name()!r} não definido")

    assert erros == [], "Encontrados nomes globais indefinidos:\n" + "\n".join(erros)


def test_listar_pacientes_calcula_retorno_e_tags_sem_erro(monkeypatch):
    cid, pid = uuid4(), uuid4()
    agora = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
    sete_meses_atras = agora - timedelta(days=215)

    linhas_falsas = [
        {
            "id": pid,
            "name": "Paula Rodrigues",
            "phone": "+5516991289152",
            "birth_date": None,
            "origin": "whatsapp",
            "crm_stage": "confirmado",
            "created_at": sete_meses_atras,
            "drive_url": None,
            "convenio": "convenio",
            "insurance_id": uuid4(),
            "arquivado_em": None,
            "ia_bloqueada": False,
            "optout_disparos": False,
            "tem_consultas": True,
            "_realizadas": 2,
            "notas": 3,
            "dentista_referencia": "Dra. Ana Lima",
            "ultima_consulta": sete_meses_atras,
            "proxima_consulta": None,
            "foto_versao": 123,
            "_abertos": [],
            "_nome_convenio": "Uniodonto",
        }
    ]

    class CursorPacientes:
        def execute(self, sql, params=None):
            assert "from patients p" in sql.lower()
            return self

        def fetchall(self):
            return [dict(x) for x in linhas_falsas]

    class ConnPacientes:
        def cursor(self, **_):
            return CursorPacientes()

    monkeypatch.setattr(
        servico,
        "carregar_clinica_leitura",
        lambda conn, clinic_id: {"id": cid, "name": "Clínica Rodrigues", "tz": TZ, "timezone": "America/Sao_Paulo", "settings": {"retorno_meses": 6}},
    )
    monkeypatch.setattr(
        mod_acesso,
        "obter_usuario",
        lambda request, response, conn=None, pode_renovar=True: Usuario(
            id=uuid4(), email="adm@clinica.com", nome="Admin", super_admin=False, trocar_senha=False, clinicas={cid: "clinic_admin"}
        ),
    )
    app.dependency_overrides[get_conn] = lambda: ConnPacientes()
    try:
        client = TestClient(app)
        resp = client.get(f"/api/clinics/{cid}/patients")
        assert resp.status_code == 200
        dados = resp.json()
        assert len(dados) == 1
        assert dados[0]["name"] == "Paula Rodrigues"
        assert dados[0]["retorno_vencido"] is True
        assert dados[0]["retorno_em"] is not None
        codigos_tags = {t["codigo"] for t in dados[0]["tags"]}
        assert {"recorrente", "convenio"} <= codigos_tags
    finally:
        app.dependency_overrides.pop(get_conn, None)


def test_conversas_unificam_whatsapp_e_web_do_mesmo_paciente(monkeypatch):
    cid, pid = uuid4(), uuid4()
    cv_web, cv_zap = uuid4(), uuid4()
    t_web = datetime(2026, 11, 22, 22, 0, tzinfo=UTC)
    t_zap = datetime(2026, 11, 24, 23, 42, tzinfo=UTC)
    sqls_executados: list[str] = []
    status_canais = {cv_web: "humano", cv_zap: "ativa"}

    class CursorConversa:
        def __init__(self):
            self._rows = []
            self._one = None

        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            sqls_executados.append(s)
            if "with conv_paciente as" in s:
                assert "distinct on (cv.patient_id)" in s
                self._rows = [
                    {
                        "id": cv_zap,
                        "patient_id": pid,
                        "channel": "whatsapp",
                        "status": "humano",
                        "last_message_at": t_zap,
                        "name": "Paula Rodrigues",
                        "phone": "+5516991289152",
                        "ia_bloqueada": False,
                        "crm_stage": "agendado",
                        "ultima_mensagem": "Obrigada",
                        "ultima_direcao": "in",
                        "ultimo_autor": "paciente",
                        "esperando_equipe": True,
                        "consulta_id": None,
                        "proxima_consulta": None,
                        "procedimento": None,
                        "notas": 3,
                        "foto_versao": None,
                        "_realizadas": 1,
                        "_abertos": [],
                        "_convenio": "convenio",
                        "_nome_convenio": "Uniodonto",
                        "_runs": [],
                    }
                ]
            elif "select id, channel, status, last_message_at from conversations" in s:
                # Mesmo paciente com 2 linhas (web + whatsapp): whatsapp vem primeiro quando priorizado
                self._rows = [
                    {"id": cv_web, "channel": "web", "status": status_canais[cv_web], "last_message_at": t_web},
                    {"id": cv_zap, "channel": "whatsapp", "status": status_canais[cv_zap], "last_message_at": t_zap},
                ]
            elif "select id, patient_id from conversations" in s:
                self._one = {"id": params[1], "patient_id": pid}
            elif "from messages m join conversations cv on cv.id = m.conversation_id" in s:
                # Histórico unificado traz mensagens dos dois canais em ordem decrescente (invertida em Python)
                self._rows = [
                    {"id": uuid4(), "direction": "in", "author": "paciente", "content": "Obrigada", "created_at": t_zap, "canal": "whatsapp", "entrega": None},
                    {"id": uuid4(), "direction": "out", "author": "isis", "content": "Tchau, Paula!", "created_at": t_web, "canal": "web", "entrega": None},
                ]
            elif "from agent_runs" in s:
                self._rows = []
            return self

        def fetchall(self):
            return [dict(r) for r in self._rows]

        def fetchone(self):
            return self._one

    class ConnConversa:
        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            sqls_executados.append(s)
            if "select ia_bloqueada from patients" in s:
                self._one = (False,)
            elif "update conversations set status = %s where clinic_id = %s and patient_id = %s" in s:
                novo_status = params[0]
                for k in status_canais:
                    status_canais[k] = novo_status
                self._one = None
            else:
                self._one = None
            return self

        def fetchone(self):
            return self._one

        def fetchall(self):
            return []

        def cursor(self, **_):
            return CursorConversa()

    monkeypatch.setattr(
        servico,
        "carregar_clinica_leitura",
        lambda conn, clinic_id: {"id": cid, "name": "Clínica Rodrigues", "tz": TZ, "timezone": "America/Sao_Paulo", "settings": {}},
    )
    monkeypatch.setattr(
        servico,
        "carregar_clinica",
        lambda conn, clinic_id: {"id": cid, "name": "Clínica Rodrigues", "tz": TZ, "timezone": "America/Sao_Paulo", "settings": {}},
    )
    monkeypatch.setattr("app.api.painel.crm.registrar", lambda *a, **kw: None)
    monkeypatch.setattr("app.api.painel.avisar", lambda *a, **kw: None)
    monkeypatch.setattr(
        mod_acesso,
        "obter_usuario",
        lambda request, response, conn=None, pode_renovar=True: Usuario(
            id=uuid4(), email="adm@clinica.com", nome="Admin", super_admin=False, trocar_senha=False, clinicas={cid: "clinic_admin"}
        ),
    )

    app.dependency_overrides[get_conn] = lambda: ConnConversa()
    try:
        client = TestClient(app)

        # 1. Lista unificada: devolve apenas 1 Paula Rodrigues
        r_lista = client.get(f"/api/clinics/{cid}/conversations")
        assert r_lista.status_code == 200
        itens = r_lista.json()
        assert len(itens) == 1
        assert itens[0]["name"] == "Paula Rodrigues"

        # 2. Histórico do paciente junta mensagens do site (web) e do WhatsApp em ordem cronológica
        r_conv = client.get(f"/api/clinics/{cid}/patients/{pid}/conversation")
        assert r_conv.status_code == 200
        corpo = r_conv.json()
        assert corpo["conversa"]["status"] == "humano"
        assert [m["content"] for m in corpo["mensagens"]] == ["Tchau, Paula!", "Obrigada"]
        assert [m["canal"] for m in corpo["mensagens"]] == ["web", "whatsapp"]

        # 3. Assumir conversa sincroniza todos os canais abertos daquele paciente
        r_take = client.post(f"/api/clinics/{cid}/conversations/{cv_zap}/takeover")
        assert r_take.status_code == 200
        assert status_canais == {cv_web: "humano", cv_zap: "humano"}
    finally:
        app.dependency_overrides.pop(get_conn, None)
