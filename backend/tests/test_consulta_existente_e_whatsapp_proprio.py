"""Testes sem banco para D133 (aviso de consulta futura existente) e D134 (mensagens enviadas pelo celular/WhatsApp Web)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app import convenios, tratamentos
from app.agenda import regras as R, servico
from app.api import webhooks
from app.agent import contexto
from app.agent.ferramentas import Sessao, criar_ferramentas
from app.canais import waha, whatsapp
from app.config import get_settings
from app.main import app
from app.painel import chat, crm

TZ = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 2, 19, 14, tzinfo=TZ)
SESSAO = "clinica-rodrigues"


# ---------------------------------------------------------------------------
# D133: avisar quando já existe consulta futura marcada (caso da Paula)
# ---------------------------------------------------------------------------
def test_horarios_livres_e_prompt_avisam_quando_ja_existe_consulta_futura(monkeypatch):
    cid, pid, cvid, sid, prof_id = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()

    class CursorFalso:
        def __init__(self, rows=None):
            self._rows = rows or []

        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())
            if "from services where clinic_id" in s:
                self._rows = [{"id": sid, "name": "Avaliação", "bookable_by_ai": True}]
            elif "from professionals where clinic_id" in s:
                self._rows = [{"id": prof_id, "name": "Dra. Ana Lima"}]
            return self

        def fetchall(self):
            return self._rows

    class ConnFalsa:
        def cursor(self, **_):
            return CursorFalso()

    monkeypatch.setattr(servico, "conferir_faltas", lambda *a, **k: None)
    monkeypatch.setattr(tratamentos, "conferir_marcacao", lambda *a, **k: None)
    monkeypatch.setattr(tratamentos, "futuras_que_contam", lambda *a, **k: 0)
    monkeypatch.setattr(tratamentos, "aberto", lambda *a, **k: None)
    monkeypatch.setattr(
        servico,
        "horarios_livres",
        lambda *a, **k: [
            {
                "starts_at": datetime(2026, 12, 7, 14, 0, tzinfo=TZ),
                "profissional": "Dra. Ana Lima",
                "preferido": True,
            }
        ],
    )
    monkeypatch.setattr(
        servico,
        "consultas_do_paciente",
        lambda *a, **k: [
            {
                "id": uuid4(),
                "starts_at": datetime(2026, 12, 3, 10, 30, tzinfo=TZ),
                "procedimento": "Retorno",
                "profissional": "Dra. Ana Lima",
                "status": "agendada",
            }
        ],
    )

    sessao = Sessao(
        conn=ConnFalsa(),  # type: ignore[arg-type]
        clinica={"id": cid, "name": "Clínica Rodrigues", "tz": TZ, "settings": {}, "regras": R.RegrasClinica()},
        paciente={"id": pid, "phone": "+5516991289152", "name": "Paula Rodrigues", "convenio": "convenio"},
        conversa={"id": cvid, "channel": "whatsapp", "status": "ativa"},
        agora=AGORA,
    )
    tools = {f.__name__: f for f in criar_ferramentas(sessao)}
    r = json.loads(tools["horarios_livres"]("Avaliação", "2026-12-07", turno="tarde"))
    assert r["ok"] is True
    assert any("Retorno com Dra. Ana Lima" in x and "03/12" in x for x in r["ja_tem_agendado"])
    assert "remarcar" in r["aviso_ja_agendado"]

    # No widget público do site, nunca expõe consultas existentes
    sessao.conversa["_widget_publico"] = True
    tools_pub = {f.__name__: f for f in criar_ferramentas(sessao)}
    r_pub = json.loads(tools_pub["horarios_livres"]("Avaliação", "2026-12-07", turno="tarde"))
    assert "ja_tem_agendado" not in r_pub

    prompt = contexto.PROMPT.read_text(encoding="utf-8")
    assert "Horário já marcado" in prompt and "remarcar esse" in prompt


# ---------------------------------------------------------------------------
# D134: mensagens enviadas direto pelo celular / WhatsApp Web da clínica
# ---------------------------------------------------------------------------
def _evento_proprio(**payload):
    base = {
        "id": "true_5516991289152@c.us_BBB",
        "from": "5516999990000@c.us",
        "to": "5516991289152@c.us",
        "fromMe": True,
        "body": "Oi Paula, aqui é da recepção! Tudo certo para amanhã?",
        "hasMedia": False,
        "_data": {},
    }
    return {
        "event": "message.any",
        "session": SESSAO,
        "me": {"id": "5516999990000@c.us"},
        "payload": {**base, **payload},
    }


def test_interpretar_enviada_filtra_corretamente():
    assert "message.any" in waha.EVENTOS_WEBHOOK
    m = waha.interpretar_enviada(_evento_proprio())
    assert m is not None
    assert m.telefone == "+5516991289152"
    assert m.chat_id == "5516991289152@c.us"
    assert m.id_externo == "true_5516991289152@c.us_BBB"
    assert "recepção" in m.texto

    # Mensagens recebidas (fromMe=False) em message.any são ignoradas (já entram pelo evento "message")
    assert waha.interpretar_enviada(_evento_proprio(fromMe=False)) is None
    # Conversa consigo mesmo ("Você"), grupos e status nunca entram no CRM
    assert waha.interpretar_enviada(_evento_proprio(to="5516999990000@c.us")) is None
    assert waha.interpretar_enviada(_evento_proprio(to="120363000@g.us")) is None
    assert waha.interpretar_enviada(_evento_proprio(to="status@broadcast")) is None


def test_processar_enviada_grava_no_chat_pausa_isis_e_nao_duplica_sistema(monkeypatch):
    cid, pid, cvid = uuid4(), uuid4(), uuid4()
    estado = {"status": "ativa", "gravadas": [], "eventos_crm": [], "ja_no_banco": set()}

    class ConnEnvio:
        def execute(self, sql: str, params=None):
            s = " ".join(sql.lower().split())

            class R:
                def __init__(self, one):
                    self._one = one

                def fetchone(self):
                    return self._one

            if "select exists(" in s and "outbound_messages" in s:
                return R((params[1] in estado["ja_no_banco"],))
            if "update messages set external_id" in s and "interval '15 seconds'" in s:
                return R(None)
            if "update conversations set status = 'humano'" in s:
                estado["status"] = "humano"
                return R(None)
            if "update conversations set external_chat_id" in s:
                return R(None)
            return R(None)

        def commit(self):
            pass

    monkeypatch.setattr(whatsapp, "instancia_por_sessao", lambda _c, sess: {"clinic_id": cid, "session": sess, "enabled": True})
    monkeypatch.setattr(whatsapp, "cliente_da_clinica", lambda _c, _cid: object())
    monkeypatch.setattr(whatsapp, "carregar_clinica", lambda _c, _cid: {"id": cid, "settings": {"isis_pausada_whatsapp": True}})
    monkeypatch.setattr(
        whatsapp,
        "obter_ou_criar_paciente",
        lambda _c, _cid, tel, _n, origem="whatsapp": {"id": pid, "phone": tel},
    )
    monkeypatch.setattr(
        chat,
        "_conversa",
        lambda _c, _cid, _pid, _ch: {"id": cvid, "patient_id": pid, "status": estado["status"], "external_chat_id": "5516991289152@c.us"},
    )
    monkeypatch.setattr(
        chat,
        "_gravar",
        lambda _c, _cid, _cvid, direcao, autor, texto, ext=None: (
            None
            if ext in estado["ja_no_banco"]
            else (estado["ja_no_banco"].add(ext) or estado["gravadas"].append((direcao, autor, texto, ext)) or {"id": uuid4()})
        ),
    )
    monkeypatch.setattr(crm, "registrar", lambda _c, _cid, _pid, ev, ator: estado["eventos_crm"].append((ev, ator)))
    monkeypatch.setattr(whatsapp, "avisar", lambda *a, **k: None)

    # 1) Mensagem escrita direto no celular / WhatsApp Web → entra como Equipe e pausa a Ísis na conversa
    msg_cel = waha.interpretar_enviada(_evento_proprio(id="true_5516991289152@c.us_CEL1", body="Oi! Estou respondendo pelo celular"))
    assert msg_cel is not None
    assert whatsapp.processar_enviada_com(ConnEnvio(), msg_cel) is True
    assert estado["status"] == "humano"
    assert estado["gravadas"] == [("out", "recepcao", "Oi! Estou respondendo pelo celular", "true_5516991289152@c.us_CEL1")]
    assert estado["eventos_crm"] == [("recepcao_respondeu", "recepcao")]

    # 2) Mensagem enviada pelo próprio sistema (em voo ou já com ID registrado) → NÃO duplica!
    voo = waha.marcar_envio_em_voo(SESSAO, "5516991289152@c.us", "Lembrete automático")
    msg_voo = waha.interpretar_enviada(_evento_proprio(id="true_5516991289152@c.us_SYS1", body="Lembrete automático"))
    assert msg_voo is not None
    assert whatsapp.processar_enviada_com(ConnEnvio(), msg_voo) is False
    waha.descartar_envio_em_voo(voo)

    waha.registrar_id_do_sistema(SESSAO, "true_5516991289152@c.us_SYS2")
    msg_id = waha.interpretar_enviada(_evento_proprio(id="true_5516991289152@c.us_SYS2", body="Confirmação enviada"))
    assert msg_id is not None
    assert whatsapp.processar_enviada_com(ConnEnvio(), msg_id) is False
    assert len(estado["gravadas"]) == 1


def test_webhook_roteia_message_any_sem_duplicar_recebidas(monkeypatch):
    monkeypatch.setattr(get_settings(), "waha_webhook_hmac_key", "segredo-teste")
    enviadas_proprias, recebidas = [], []
    monkeypatch.setattr(webhooks.whatsapp, "processar_enviada", lambda m: enviadas_proprias.append(m))
    monkeypatch.setattr(webhooks.whatsapp, "processar", lambda m: recebidas.append(m))

    def post(ev: dict):
        corpo = json.dumps(ev).encode()
        ass = hmac.new(b"segredo-teste", corpo, hashlib.sha512).hexdigest()
        return TestClient(app).post("/webhooks/waha", content=corpo, headers={"X-Webhook-Hmac": ass})

    # message.any com fromMe=True → vai para processar_enviada
    assert post(_evento_proprio()).json() == {"ok": True}
    assert len(enviadas_proprias) == 1 and len(recebidas) == 0

    # message.any com fromMe=False → ignorada (a recebida já entra pelo evento "message")
    r = post(_evento_proprio(fromMe=False, **{"from": "5516991289152@c.us"}))
    assert r.json() == {"ok": True, "ignorada": True}
    assert len(enviadas_proprias) == 1 and len(recebidas) == 0
