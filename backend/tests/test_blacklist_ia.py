"""Issue #4 — blacklist da IA: assistente não responde; mensagens chegam para a equipe com notificação."""

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from app import notificacoes as N
from app.agenda.erros import AgendaError
from app.api.painel import EdicaoPaciente, NovoBloqueioIA
from app.canais import whatsapp
from app.canais.waha import MensagemEntrada
from app.painel import chat
from tests.test_acesso import _como, _usuario, cliente  # noqa: F401 — fixture reaproveitada
from tests.test_whatsapp import SESSAO, SemCommit, WahaFalso, isis_falsa, ligada  # noqa: F401

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------
# Testes unitários (rodam sem banco)
# ---------------------------------------------------------------------------
def test_erro_ia_bloqueada_mapeia_para_409():
    e = AgendaError("IA_BLOQUEADA", "Bloqueado")
    assert e.status_http == 409


def test_modelos_api_blacklist():
    assert EdicaoPaciente(ia_bloqueada=True).model_dump(exclude_unset=True) == {"ia_bloqueada": True}
    novo = NovoBloqueioIA(telefone="(16) 99112-4578", nome="Fornecedor Dental")
    assert novo.telefone == "(16) 99112-4578" and novo.nome == "Fornecedor Dental"


def test_texto_notificacao_blacklist():
    clinica = {"tz": TZ}
    termos = {"atendimento": "consulta", "uma": "uma", "o": "a"}
    base = {"tipo": "humano", "detalhe": "Enviei o boleto", "extra": "blacklist"}
    assert N._texto({**base, "nome": None, "telefone": "+5516991124578"}, clinica, termos, "Ísis") == (
        "+5516991124578 esperando contato", "Enviei o boleto",
    )
    assert N._texto({**base, "nome": "Dental Supply", "telefone": "+5516991124578"}, clinica, termos, "Ísis") == (
        "Dental Supply esperando contato", "Enviei o boleto",
    )
    assert N._texto({**base, "extra": None, "nome": "Maria", "telefone": "+5516991124578"}, clinica, termos, "Ísis") == (
        "Maria aguardando atendimento humano", "Enviei o boleto",
    )


def test_responder_nao_chama_ia_para_contato_na_blacklist(monkeypatch):
    executados: list[tuple] = []

    class ConnFalsa:
        def execute(self, sql, params=None):
            executados.append((sql, params))
            return self

        def commit(self):
            pass

    avisos: list[tuple] = []
    eventos_crm: list[tuple] = []
    monkeypatch.setattr(chat, "config_da_clinica", lambda conn, cid: {"provider": "openai", "model": "gpt"})
    monkeypatch.setattr(chat.uso_ia, "pausada", lambda conn, cid: False)
    monkeypatch.setattr(chat, "isis_pausada_no_whatsapp", lambda clinica: False)
    monkeypatch.setattr(chat.crm, "registrar", lambda *a, **kw: eventos_crm.append(a))
    monkeypatch.setattr(chat, "avisar", lambda *a: avisos.append(a))
    monkeypatch.setattr(chat.isis, "responder", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("IA não deveria ser chamada")))

    cid, pid, cvid = uuid4(), uuid4(), uuid4()
    conversa = {"id": cvid, "channel": "whatsapp", "status": "ativa"}
    paciente = {"id": pid, "ia_bloqueada": True}
    novas = chat._responder(ConnFalsa(), {"id": cid, "settings": {}}, paciente, conversa, "Oi, sou fornecedor", datetime.now(TZ))

    assert novas == []
    assert conversa["status"] == "humano"
    assert any("status = 'humano'" in sql for sql, _ in executados)
    assert any(ev[3] == "aguardando_humano" for ev in eventos_crm)
    assert [a[1:] for a in avisos] == [(cid, "conversa", cvid)]


def test_processar_pula_resposta_automatica_lembrete_para_blacklist(monkeypatch):
    class ConnFalsa:
        def execute(self, sql, params=None):
            return self

        def fetchone(self):
            return None

    cid, pid, cvid = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(chat, "_gravar", lambda *a, **kw: {"id": uuid4(), "created_at": datetime.now(TZ), "content": a[5]})
    monkeypatch.setattr(chat.crm, "registrar", lambda *a, **kw: None)
    monkeypatch.setattr(chat, "avisar", lambda *a: None)
    monkeypatch.setattr(chat.lembretes, "tratar_resposta", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("lembrete não deveria rodar")))

    conversa = {"id": cvid, "channel": "whatsapp", "status": "humano"}
    paciente = {"id": pid, "ia_bloqueada": True}
    novas = chat.processar(ConnFalsa(), {"id": cid, "settings": {}}, paciente, conversa, "1")
    assert len(novas) == 1


# ---------------------------------------------------------------------------
# Integração com banco (pula automaticamente sem DATABASE_URL)
# ---------------------------------------------------------------------------
def test_blacklist_bloqueia_ia_e_notifica_ate_equipe_responder(cliente, conn, ligada, isis_falsa):  # noqa: F811
    rec = _como(cliente, _usuario(conn, clinic_id=ligada.id, papel="reception"))
    base = f"/api/clinics/{ligada.id}"
    tel = "+5516991124578"

    r = rec.post(f"{base}/patients/blacklist", json={"telefone": tel, "nome": "Fornecedor Dental"})
    assert r.status_code == 201 and r.json()["ia_bloqueada"] is True
    pid = r.json()["id"]

    # aparece no filtro de blacklist
    assert pid in {p["id"] for p in rec.get(f"{base}/patients?blacklist=true").json()}

    # fornecedor manda texto e foto: IA não responde, não digita, mas gera notificação
    w = WahaFalso()
    whatsapp.processar_com(
        SemCommit(conn),
        MensagemEntrada(sessao=SESSAO, chat_id="5516991124578@c.us", telefone=tel, texto="Enviei a nota fiscal", id_externo="m1"),
        cliente=w, agrupar=True,
    )
    whatsapp.processar_com(
        SemCommit(conn),
        MensagemEntrada(sessao=SESSAO, chat_id="5516991124578@c.us", telefone=tel, texto="", id_externo="m2", midia="foto"),
        cliente=w, agrupar=True,
    )
    assert w.enviadas == [] and w.digitou == 0

    notif = N.listar(conn, ligada.id, uuid4())
    assert notif["aguardando"] == 1
    assert notif["itens"][0]["titulo"] == "Fornecedor Dental esperando contato"

    # não deixa devolver para a Ísis enquanto estiver na blacklist
    cv = rec.get(f"{base}/patients/{pid}/conversation").json()
    assert cv["ia_bloqueada"] is True and cv["conversa"]["status"] == "humano"
    assert rec.post(f"{base}/conversations/{cv['conversa']['id']}/release").status_code == 409

    # equipe responde: a notificação some automaticamente
    conn.execute(
        "insert into messages (clinic_id, conversation_id, direction, author, content) values (%s, %s, 'out', 'recepcao', 'Recebido!')",
        (ligada.id, cv["conversa"]["id"]),
    )
    assert N.listar(conn, ligada.id, uuid4())["aguardando"] == 0

    # removendo da blacklist: conversa volta para ativa e IA volta a responder
    assert rec.patch(f"{base}/patients/{pid}", json={"ia_bloqueada": False}).status_code == 200
    assert rec.get(f"{base}/patients/{pid}/conversation").json()["conversa"]["status"] == "ativa"
