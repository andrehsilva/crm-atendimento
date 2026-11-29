"""Issue #6 — lembrete inteligente: '2 Remarcar' imediato + link do Google Maps e orientações para 1ª visita."""

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.agenda import servico as S
from app.agenda.erros import AgendaError
from app.api.configuracoes import Perfil, salvar_perfil
from app.mensagens import lembretes
from app.mensagens import regras as R
from app.painel import avisos, chat
from tests.conftest import AGORA, TZ as TZ_CONF, as_
from tests.test_lembretes import SESSAO, TEL, WahaFalso, _cfg, _lembrete_enviado, _marcar, ligada  # noqa: F401

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------
# Testes unitários puros (rodam sem banco)
# ---------------------------------------------------------------------------
def test_link_maps_prioriza_url_propria_e_gera_fallback_pelo_endereco():
    # Sem endereço nem URL própria -> None
    assert avisos.link_maps({"address": None, "settings": {}}) is None
    assert avisos.link_maps({"address": "   ", "settings": {"maps_url": "  "}}) is None

    # Fallback automático pelo endereço cadastrado
    url_auto = avisos.link_maps({"address": "Av. Paulista, 1000 - São Paulo", "settings": {}})
    assert url_auto is not None
    assert url_auto.startswith("https://www.google.com/maps/search/?api=1&query=")
    assert "Paulista" in url_auto

    # URL própria da clínica prevalece sobre o fallback
    url_propria = "https://maps.app.goo.gl/clinica123"
    assert avisos.link_maps({"address": "Av. Paulista, 1000", "settings": {"maps_url": url_propria}}) == url_propria


def test_bloco_primeira_visita_com_e_sem_endereco():
    clinica = {
        "address": "Rua das Flores, 100 - Centro",
        "settings": {
            "maps_url": "https://maps.app.goo.gl/abc",
            "orientacao_primeira_visita": "Chegue 10 min antes e traga documento com foto.",
        },
    }
    completo = avisos.bloco_primeira_visita(clinica, incluir_endereco=True)
    assert "📍 Rua das Flores, 100 - Centro" in completo
    assert "🗺️ Como chegar: https://maps.app.goo.gl/abc" in completo
    assert "ℹ️ Chegue 10 min antes e traga documento com foto." in completo

    sem_end = avisos.bloco_primeira_visita(clinica, incluir_endereco=False)
    assert "📍" not in sem_end
    assert "🗺️ Como chegar: https://maps.app.goo.gl/abc" in sem_end
    assert "ℹ️ Chegue 10 min antes" in sem_end


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2", "remarcar"),
        ("Remarcar", "remarcar"),
        ("2 - Remarcar", "remarcar"),
        ("Quero remarcar", "remarcar"),
        ("1 - Confirmar", "confirmar"),
        ("3 - Cancelar", "cancelar"),
        ("1 e 2", None),
    ],
)
def test_resposta_ao_lembrete_variantes(texto, esperado):
    assert R.resposta_ao_lembrete(texto) == esperado


def test_escolher_opcoes_remarcacao_prioriza_dias_distintos_e_mesmo_turno():
    prof_id = uuid4()
    atual = datetime(2026, 11, 24, 14, 0, tzinfo=TZ)  # terça às 14:00 (tarde)

    def slot(dia: int, hora: int, minuto: int = 0) -> dict:
        ini = datetime(2026, 11, dia, hora, minuto, tzinfo=TZ)
        return {"starts_at": ini, "professional_id": prof_id, "profissional": "Dra. Ana", "preferido": True}

    slots = [
        slot(24, 14, 0),   # exatamente o horário atual -> ignorado
        slot(24, 16, 0),   # mesmo dia -> só entra se faltarem outros dias
        slot(25, 8, 0),
        slot(25, 8, 30),
        slot(25, 14, 0),   # quarta 14:00 -> mais próximo de 14:00!
        slot(26, 9, 0),
        slot(26, 14, 30),  # quinta 14:30 -> mais próximo de 14:00!
        slot(27, 10, 0),
        slot(27, 13, 30),  # sexta 13:30 -> mais próximo de 14:00!
    ]
    escolhidos = lembretes.escolher_opcoes_remarcacao(slots, atual, TZ, limite=3)
    assert [(s["starts_at"].day, s["starts_at"].hour, s["starts_at"].minute) for s in escolhidos] == [
        (25, 14, 0),
        (26, 14, 30),
        (27, 13, 30),
    ]


def test_escolher_opcoes_remarcacao_espaca_horarios_quando_so_ha_um_dia():
    prof_id = uuid4()
    atual = datetime(2026, 11, 24, 14, 0, tzinfo=TZ)

    def slot(hora: int, minuto: int = 0) -> dict:
        return {
            "starts_at": datetime(2026, 11, 25, hora, minuto, tzinfo=TZ),
            "professional_id": prof_id,
            "profissional": "Dra. Ana",
        }

    slots = [slot(9, 0), slot(13, 30), slot(14, 0), slot(14, 30), slot(16, 30)]
    escolhidos = lembretes.escolher_opcoes_remarcacao(slots, atual, TZ, limite=3)
    # Escolhe 14:00 primeiro, depois prioriza opções a >= 2 h de distância (09:00 e 16:30)
    assert [(s["starts_at"].hour, s["starts_at"].minute) for s in escolhidos] == [(9, 0), (14, 0), (16, 30)]


def test_montar_resposta_remarcacao_respeita_segmento_e_profissionais():
    clinica_estetica = {"name": "Studio Bela", "tz": TZ, "settings": {"segmento": "estetica"}}
    consulta = {"profissional": "Dra. Ana", "procedimento": "Limpeza de pele"}
    opcoes = [
        {"starts_at": datetime(2026, 11, 25, 14, 0, tzinfo=TZ), "profissional": "Dra. Ana"},
        {"starts_at": datetime(2026, 11, 26, 15, 0, tzinfo=TZ), "profissional": "Dr. Bruno"},
    ]
    msg = lembretes.montar_resposta_remarcacao(clinica_estetica, "Mariana Costa", consulta, opcoes)
    assert "Mariana" in msg
    assert "seu atendimento" in msg
    assert "• quarta-feira, 25/11 às 14:00 (Dra. Ana)" in msg
    assert "• quinta-feira, 26/11 às 15:00 (Dr. Bruno)" in msg


def test_tratar_resposta_1_adiciona_maps_apenas_na_primeira_visita(monkeypatch):
    cid, pid, cvid, aid = uuid4(), uuid4(), uuid4(), uuid4()
    agora = datetime(2026, 11, 23, 10, 0, tzinfo=TZ)
    clinica = {
        "id": cid,
        "name": "Clínica Sorriso",
        "tz": TZ,
        "address": "Av. Brasil, 500",
        "settings": {"orientacao_primeira_visita": "Traga documento com foto."},
    }
    paciente = {"id": pid, "name": "Carla Dias", "phone": "+5511977771234"}
    conversa = {"id": cvid, "channel": "whatsapp", "status": "ativa"}
    consulta = {
        "id": aid,
        "status": "agendada",
        "starts_at": datetime(2026, 11, 24, 9, 0, tzinfo=TZ),
        "procedimento": "Limpeza",
        "profissional": "Dra. Ana",
    }

    monkeypatch.setattr(lembretes, "_lembrete_respondido", lambda *a: {"id": uuid4(), "appointment_id": aid})
    monkeypatch.setattr(S, "detalhar", lambda *a: consulta)
    monkeypatch.setattr(S, "mudar_status", lambda *a, **kw: {**consulta, "status": "confirmada"})
    monkeypatch.setattr(lembretes, "avisar", lambda *a: None)

    # Paciente novo (1ª visita): recebe endereço + link do Maps + orientação na confirmação!
    monkeypatch.setattr(lembretes, "eh_primeira_visita", lambda *a: True)
    r_novo = lembretes.tratar_resposta(object(), clinica, paciente, conversa, "Confirmar", agora)
    assert r_novo is not None
    assert "confirmada ✅" in r_novo
    assert "📍 Av. Brasil, 500" in r_novo
    assert "🗺️ Como chegar: https://www.google.com/maps/search/" in r_novo
    assert "ℹ️ Traga documento com foto." in r_novo

    # Paciente recorrente: resposta enxuta, sem bloco repetitivo
    monkeypatch.setattr(lembretes, "eh_primeira_visita", lambda *a: False)
    r_recorrente = lembretes.tratar_resposta(object(), clinica, paciente, conversa, "1", agora)
    assert r_recorrente is not None
    assert "confirmada ✅" in r_recorrente
    assert "🗺️ Como chegar" not in r_recorrente
    assert "Traga documento" not in r_recorrente


def test_tratar_resposta_2_sugere_horarios_sem_ia_e_respeita_pausa(monkeypatch):
    cid, pid, cvid, aid, sid, prof_id = uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    agora = datetime(2026, 11, 23, 10, 0, tzinfo=TZ)
    clinica = {"id": cid, "name": "Clínica Sorriso", "tz": TZ, "address": "Av. Brasil, 500", "settings": {}}
    paciente = {"id": pid, "name": "Carla Dias", "phone": "+5511977771234"}
    conversa = {"id": cvid, "channel": "whatsapp", "status": "ativa"}
    consulta = {
        "id": aid,
        "status": "agendada",
        "service_id": sid,
        "professional_id": prof_id,
        "starts_at": datetime(2026, 11, 24, 9, 0, tzinfo=TZ),
        "procedimento": "Limpeza",
        "profissional": "Dra. Ana",
    }

    monkeypatch.setattr(lembretes, "_lembrete_respondido", lambda *a: {"id": uuid4(), "appointment_id": aid})
    monkeypatch.setattr(S, "detalhar", lambda *a: consulta)
    monkeypatch.setattr(
        S,
        "horarios_livres",
        lambda *a, **kw: [
            {"starts_at": datetime(2026, 11, 25, 9, 0, tzinfo=TZ), "professional_id": prof_id, "profissional": "Dra. Ana", "preferido": True},
            {"starts_at": datetime(2026, 11, 26, 9, 30, tzinfo=TZ), "professional_id": prof_id, "profissional": "Dra. Ana", "preferido": True},
            {"starts_at": datetime(2026, 11, 27, 10, 0, tzinfo=TZ), "professional_id": prof_id, "profissional": "Dra. Ana", "preferido": True},
        ],
    )

    r = lembretes.tratar_resposta(object(), clinica, paciente, conversa, "2", agora)
    assert r is not None
    assert "Dra. Ana" in r
    assert "quarta-feira, 25/11 às 09:00" in r
    assert "quinta-feira, 26/11 às 09:30" in r
    assert "sexta-feira, 27/11 às 10:00" in r

    # "3 - Cancelar" continua retornando None (vai para a Ísis)
    assert lembretes.tratar_resposta(object(), clinica, paciente, conversa, "3", agora) is None

    # Conversa em modo humano ou Ísis pausada no WhatsApp (D79): "2" retorna None para ir à equipe
    assert lembretes.tratar_resposta(object(), clinica, paciente, {**conversa, "status": "humano"}, "2", agora) is None
    clinica_pausada = {**clinica, "settings": {"isis_pausada_whatsapp": True}}
    assert lembretes.tratar_resposta(object(), clinica_pausada, paciente, conversa, "2", agora) is None


def test_salvar_perfil_recusa_maps_url_sem_http(monkeypatch):
    import app.api.configuracoes as cfg_api

    monkeypatch.setattr(cfg_api, "_admin", lambda req, cid, conn: {"id": cid})
    with pytest.raises(AgendaError) as exc:
        salvar_perfil(uuid4(), Perfil(nome="Clínica X", maps_url="maps.google.com/sem-protocolo"), request=object(), conn=object())
    assert exc.value.codigo == "DADOS_INVALIDOS"


# ---------------------------------------------------------------------------
# Integração com banco (roda quando DATABASE_URL está definido)
# ---------------------------------------------------------------------------
def test_fluxo_completo_primeira_visita_e_remarcacao_no_banco(conn, ligada):  # noqa: F811
    from psycopg.types.json import Jsonb

    conn.execute(
        "update clinics set address = %s, settings = coalesce(settings, '{}'::jsonb) || %s where id = %s",
        (
            "Rua Augusta, 250 - Consolação",
            Jsonb({"orientacao_primeira_visita": "Chegue 10 min antes com RG."}),
            ligada.id,
        ),
    )
    c, cl, p, cv = _lembrete_enviado(conn, ligada)

    # Confirmação e lembrete de 1ª visita incluem link do Maps e orientação
    corpos = dict(
        conn.execute("select kind, body from outbound_messages where appointment_id = %s", (c["id"],)).fetchall()
    )
    assert "🗺️ Como chegar:" in corpos["confirmacao"]
    assert "Chegue 10 min antes com RG." in corpos["confirmacao"]
    assert "🗺️ Como chegar:" in corpos["lembrete"]

    # Responder "2" sugere até 3 horários livres sem alterar o status da consulta ainda
    sugestao = lembretes.tratar_resposta(conn, cl, p, cv, "2", as_(23, 10))
    assert sugestao and "• " in sugestao
    assert S.detalhar(conn, ligada.id, c["id"])["status"] == "agendada"
