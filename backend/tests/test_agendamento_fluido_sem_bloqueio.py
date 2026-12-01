"""Testes sem banco para o fluxo de agendamento fluido e sem bloqueio de convênio (D132)."""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from psycopg import errors

from app import convenios, tratamentos
from app.agenda import regras as R, servico
from app.agenda.erros import AgendaError
from app.agent import contexto
from app.agent.ferramentas import Sessao, criar_ferramentas

TZ = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 1, 18, 50, tzinfo=TZ)


class _CursorFalso:
    def __init__(self, estado: dict):
        self.estado = estado
        self._rows: list = []
        self._one = None

    def execute(self, sql: str, params=None):
        s = " ".join(sql.lower().split())
        if "from services where clinic_id" in s:
            self._rows = [{"id": self.estado["sid"], "name": "Limpeza (profilaxia)", "bookable_by_ai": True}]
        elif "from professionals where clinic_id" in s:
            self._rows = [{"id": self.estado["prof_id"], "name": "Dra. Ana Lima"}]
        elif "select id, name, active from clinic_insurances" in s:
            self._rows = list(self.estado["convenios"])
        elif "from action_tokens" in s and "for update" in s:
            tok = self.estado["tokens"].get(str(params[0]))
            self._one = {**tok, "expirado": False} if tok else None
        else:
            self._rows = []
            self._one = None
        return self

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._one


class _ConnFalsa:
    def __init__(self, estado: dict, *, rejeitar_a_definir: bool = False):
        self.estado = estado
        self.rejeitar_a_definir = rejeitar_a_definir

    def cursor(self, **_):
        return _CursorFalso(self.estado)

    @contextmanager
    def transaction(self):
        copia_chamadas = list(self.estado["marcar_chamadas"])
        try:
            yield
        except BaseException:
            self.estado["marcar_chamadas"] = copia_chamadas
            raise

    def execute(self, sql: str, params=None):
        s = " ".join(sql.lower().split())
        res = _CursorFalso(self.estado)
        if "insert into action_tokens" in s:
            tid = uuid4()
            self.estado["tokens"][str(tid)] = {
                "id": tid,
                "action": params[2],
                "payload": params[3].obj,
                "resumo": params[4],
                "created_at": AGORA,
                "used_at": None,
            }
            res._one = (tid,)
        elif "select exists(select 1 from appointments" in s:
            res._one = (False,)
        elif "select exists(select 1 from messages" in s:
            res._one = (self.estado["paciente_respondeu"],)
        elif "update patients set name =" in s:
            self.estado["nome_salvo"] = params[0]
        elif "update patients set convenio = 'a_definir'" in s:
            if self.rejeitar_a_definir:
                raise errors.CheckViolation("patients_convenio_check")
            self.estado["convenio_banco"] = "a_definir"
        elif "update patients set convenio = null" in s:
            self.estado["convenio_banco"] = None
        elif "update patients set convenio = 'particular'" in s:
            self.estado["convenio_banco"] = "particular"
        elif "update action_tokens set used_at" in s:
            self.estado["tokens"][str(params[0])]["used_at"] = AGORA
        elif "select status from appointments" in s:
            res._one = ("agendada",)
        elif "from outbound_messages" in s:
            res._one = None
        return res


def _montar_sessao(monkeypatch, *, nome=None, convenio=None, rejeitar_a_definir=False):
    cid, pid, cvid, sid, prof_id = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    estado = {
        "sid": sid,
        "prof_id": prof_id,
        "convenios": [{"id": uuid4(), "name": "Uniodonto", "active": True}],
        "tokens": {},
        "paciente_respondeu": False,
        "nome_salvo": nome,
        "convenio_banco": convenio,
        "marcar_chamadas": [],
    }
    conn = _ConnFalsa(estado, rejeitar_a_definir=rejeitar_a_definir)
    monkeypatch.setattr("app.agent.ferramentas.avisar", lambda *a, **k: None)
    monkeypatch.setattr(servico, "conferir_faltas", lambda *a, **k: None)
    monkeypatch.setattr(tratamentos, "conferir_marcacao", lambda *a, **k: None)

    def _marcar_falso(_conn, _cid, *, telefone, nome, professional_id, service_id, inicio, ator, origem="web", agora=None):
        if not nome:
            raise AgendaError("NOME_OBRIGATORIO", "Preciso do nome completo do paciente para marcar.")
        estado["marcar_chamadas"].append({"nome": nome, "inicio": inicio})
        return {
            "id": uuid4(),
            "procedimento": "Limpeza (profilaxia)",
            "profissional": "Dra. Ana Lima",
            "starts_at": inicio,
            "status": "agendada",
        }

    monkeypatch.setattr(servico, "marcar", _marcar_falso)
    sessao = Sessao(
        conn=conn,  # type: ignore[arg-type]
        clinica={"id": cid, "name": "Clínica Rodrigues", "tz": TZ, "settings": {}, "regras": R.RegrasClinica()},
        paciente={"id": pid, "phone": "+5516999991111", "name": nome, "convenio": convenio},
        conversa={"id": cvid, "channel": "whatsapp", "status": "ativa"},
        agora=AGORA,
    )
    return sessao, {f.__name__: f for f in criar_ferramentas(sessao)}, estado


def test_preparar_agendamento_ja_roda_sem_nome_nem_convenio_e_fecha_em_um_passo(monkeypatch):
    sessao, tools, estado = _montar_sessao(monkeypatch, nome=None, convenio=None)

    # Passo 1: paciente escolheu 13h → prepara na hora sem bloquear por nome ou convênio
    prep = json.loads(tools["preparar_agendamento"]("Limpeza", "2026-12-07T13:00", "Dra. Ana Lima"))
    assert prep["ok"] is True
    assert "nome completo" in prep["proximo_passo"]
    assert "convênio" in prep["proximo_passo"]
    assert sessao.paciente["name"] is None  # a validação simulada não sujou o cadastro

    # Passo 2: paciente responde "Hugo Rodrigues, ainda vou decidir" → salva, registra a_definir e já confirma!
    estado["paciente_respondeu"] = True
    assert json.loads(tools["salvar_nome"]("Hugo Rodrigues"))["ok"] is True
    reg = json.loads(tools["registrar_convenio"]("ainda não sei"))
    assert reg["ok"] is True and reg["registrado"] == "A definir"
    conf = json.loads(tools["confirmar_acao"](prep["token"]))
    assert conf["ok"] is True
    assert estado["convenio_banco"] == "a_definir"
    assert len(estado["marcar_chamadas"]) == 1  # primeira no _validar foi simulada; a real gravou Hugo Rodrigues
    assert estado["marcar_chamadas"][-1]["nome"] == "Hugo Rodrigues"


def test_confirmar_acao_sem_resposta_de_convenio_nao_trava_e_marca_a_definir(monkeypatch):
    sessao, tools, estado = _montar_sessao(monkeypatch, nome="Hugo Rodrigues", convenio=None, rejeitar_a_definir=True)

    prep = json.loads(tools["preparar_agendamento"]("Limpeza", "2026-12-07T13:00", "Dra. Ana Lima"))
    assert prep["ok"] is True
    estado["paciente_respondeu"] = True

    # Mesmo que o paciente diga apenas "então deixa marcado" sem escolher convênio (e até sem migration 0040), confirma!
    conf = json.loads(tools["confirmar_acao"](prep["token"]))
    assert conf["ok"] is True
    assert sessao.paciente["convenio"] == "a_definir"
    assert convenios.rotulo(sessao.conn, sessao.paciente) == "A definir"


def test_confirmar_acao_continua_exigindo_nome_completo(monkeypatch):
    _sessao, tools, estado = _montar_sessao(monkeypatch, nome=None, convenio="particular")

    prep = json.loads(tools["preparar_agendamento"]("Limpeza", "2026-12-07T13:00", "Dra. Ana Lima"))
    assert prep["ok"] is True
    estado["paciente_respondeu"] = True

    # Se tentar confirmar sem nome salvo, recusa mas mantém o token válido para depois de salvar o nome
    recusa = json.loads(tools["confirmar_acao"](prep["token"]))
    assert recusa["ok"] is False and recusa["erro"] == "NOME_OBRIGATORIO"

    assert json.loads(tools["salvar_nome"]("Hugo Rodrigues"))["ok"] is True
    assert json.loads(tools["confirmar_acao"](prep["token"]))["ok"] is True


def test_tags_e_prompt_orientam_fluxo_sem_interromper_agendamento():
    tags = tratamentos.montar_tags(0, [], "a_definir", None)
    assert {"codigo": "a_definir", "rotulo": "Convênio a definir"} in tags

    prompt_base = contexto.PROMPT.read_text(encoding="utf-8")
    assert "não interrompa o agendamento" in prompt_base
    assert 'tipo="a_definir"' in prompt_base
