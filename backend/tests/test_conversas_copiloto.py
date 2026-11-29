"""Issue #5 — Resumo automático no handoff, copiloto ("Sugerir resposta") e Inbox de Conversas."""

from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.agenda import servico as S
from app.agent.ferramentas import Sessao, criar_ferramentas
from app.painel import copiloto
from tests.test_acesso import _como, _usuario, cliente  # noqa: F401

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------
# Testes unitários (rodam sem banco)
# ---------------------------------------------------------------------------
def test_extrair_handoff_pega_o_mais_recente():
    t1 = datetime(2026, 11, 29, 9, 0, tzinfo=TZ)
    t2 = datetime(2026, 11, 29, 10, 0, tzinfo=TZ)
    runs = [
        ([{"ferramenta": "horarios_livres", "args": {}}], t2),
        ([{"ferramenta": "chamar_humano", "args": {"motivo": "urgência", "resumo": "Paciente com dor aguda pedindo encaixe hoje."}}], t1),
    ]
    h = copiloto.extrair_handoff(runs)
    assert h == {
        "motivo": "urgência",
        "resumo": "Paciente com dor aguda pedindo encaixe hoje.",
        "quando": t1,
    }


def test_extrair_handoff_vazio_quando_nao_houve_transferencia():
    runs = [([{"ferramenta": "info_clinica", "argumentos": {}}], datetime(2026, 11, 29, 9, 0, tzinfo=TZ))]
    assert copiloto.extrair_handoff(runs) is None


def test_parsear_json_copiloto_aceita_bloco_markdown_e_json_puro():
    r1, s1 = copiloto.parsear_json_copiloto('```json\n{"resumo": "Quer remarcar limpeza.", "sugestao": "Olá! Qual dia prefere?"}\n```')
    assert r1 == "Quer remarcar limpeza." and s1 == "Olá! Qual dia prefere?"

    r2, s2 = copiloto.parsear_json_copiloto('{"resumo": "Dúvida sobre convênio.", "sugestao": "Atendemos Uniodonto sim!"}')
    assert r2 == "Dúvida sobre convênio." and s2 == "Atendemos Uniodonto sim!"

    r3, s3 = copiloto.parsear_json_copiloto("Texto livre sem JSON")
    assert r3 == "" and s3 == "Texto livre sem JSON"


def test_ferramenta_chamar_humano_registra_motivo_e_resumo(monkeypatch):
    executados = []

    class ConnFalsa:
        def execute(self, sql, params=None):
            executados.append((sql, params))
            return self

    from app.agent import ferramentas as F
    monkeypatch.setattr(F.crm, "registrar", lambda *a, **kw: None)
    monkeypatch.setattr(F, "avisar", lambda *a: None)

    sessao = Sessao(
        conn=ConnFalsa(),
        clinica={"id": uuid4(), "settings": {}, "tz": TZ, "regras": SimpleNamespace()},
        paciente={"id": uuid4(), "phone": "+5516991124578"},
        conversa={"id": uuid4(), "status": "ativa"},
        agora=datetime(2026, 11, 29, 10, 0, tzinfo=TZ),
    )
    chamar = next(fn for fn in criar_ferramentas(sessao) if fn.__name__ == "chamar_humano")
    chamar(motivo="encaixe", resumo="Quer encaixe hoje à tarde com Dra. Ana.")
    assert sessao.conversa["status"] == "humano"
    assert sessao.chamadas[-1]["ferramenta"] == "chamar_humano"
    assert sessao.chamadas[-1]["args"] == {
        "motivo": "encaixe",
        "resumo": "Quer encaixe hoje à tarde com Dra. Ana.",
    }


# ---------------------------------------------------------------------------
# Integração com banco (pula automaticamente sem DATABASE_URL)
# ---------------------------------------------------------------------------
def test_inbox_conversas_e_resumo_handoff(cliente, conn, clinica):  # noqa: F811
    from psycopg.types.json import Jsonb

    rec = _como(cliente, _usuario(conn, clinic_id=clinica.id, papel="reception"))
    base = f"/api/clinics/{clinica.id}"
    p = S.obter_ou_criar_paciente(conn, clinica.id, "+5516991124578", "Julia Inbox", "whatsapp")
    cv_id = conn.execute(
        "insert into conversations (clinic_id, patient_id, channel, status) values (%s, %s, 'whatsapp', 'humano') returning id",
        (clinica.id, p["id"]),
    ).fetchone()[0]
    conn.execute(
        "insert into messages (clinic_id, conversation_id, direction, author, content) values (%s, %s, 'in', 'paciente', 'Preciso de encaixe urgente')",
        (clinica.id, cv_id),
    )
    conn.execute(
        "insert into agent_runs (clinic_id, conversation_id, input, tools, output) values (%s, %s, 'Preciso de encaixe', %s, 'Transferindo')",
        (clinica.id, cv_id, Jsonb([{"ferramenta": "chamar_humano", "args": {"motivo": "urgência", "resumo": "Pede encaixe urgente por dor."}}])),
    )

    lista = rec.get(f"{base}/conversations").json()
    assert len(lista) == 1
    assert lista[0]["esperando_equipe"] is True
    assert lista[0]["handoff"]["motivo"] == "urgência"
    assert lista[0]["handoff"]["resumo"] == "Pede encaixe urgente por dor."

    detalhe = rec.get(f"{base}/patients/{p['id']}/conversation").json()
    assert detalhe["handoff"]["resumo"] == "Pede encaixe urgente por dor."
