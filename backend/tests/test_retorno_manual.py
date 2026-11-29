"""Issue #3 — histórico de datas do cliente, cálculo de retorno (6 meses) e disparo de mensagem."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.agenda import servico as S
from app.mensagens import automacoes
from tests.conftest import AGORA, as_
from tests.test_acesso import _como, _usuario, cliente  # noqa: F401 — fixture reaproveitada

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------
# Testes unitários (rodam sem banco)
# ---------------------------------------------------------------------------
def test_somar_meses_respeita_fim_de_mes():
    assert automacoes.somar_meses(date(2026, 5, 20), 6) == date(2026, 11, 20)
    assert automacoes.somar_meses(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert automacoes.somar_meses(date(2023, 8, 31), 6) == date(2024, 2, 29)  # ano bissexto


def test_calcular_retorno_sem_consulta_realizada():
    r = automacoes.calcular_retorno(None, None, agora=AGORA, tz=TZ, meses=6)
    assert r["ultima_consulta"] is None
    assert r["data_retorno"] is None
    assert r["passou_retorno"] is False
    assert r["pode_disparar"] is False


def test_calcular_retorno_antes_de_6_meses():
    ultima = datetime(2026, 7, 10, 9, 0, tzinfo=TZ)
    r = automacoes.calcular_retorno(ultima, None, agora=AGORA, tz=TZ, meses=6)
    assert r["data_retorno"] == "2027-01-10"
    assert r["dias_para_retorno"] > 0
    assert r["passou_retorno"] is False
    assert r["pode_disparar"] is False


def test_calcular_retorno_apos_6_meses_libera_disparo():
    ultima = datetime(2026, 5, 1, 9, 0, tzinfo=TZ)  # AGORA = 20/11/2026 (> 6 meses)
    r = automacoes.calcular_retorno(ultima, None, agora=AGORA, tz=TZ, meses=6)
    assert r["data_retorno"] == "2026-11-01"
    assert r["dias_para_retorno"] == -19
    assert r["passou_retorno"] is True
    assert r["pode_disparar"] is True


def test_calcular_retorno_bloqueia_quando_ja_tem_proxima_ou_optout():
    ultima = datetime(2026, 4, 1, 9, 0, tzinfo=TZ)
    proxima = datetime(2026, 11, 25, 10, 0, tzinfo=TZ)
    r_prox = automacoes.calcular_retorno(ultima, proxima, agora=AGORA, tz=TZ, meses=6)
    assert r_prox["passou_retorno"] is True and r_prox["pode_disparar"] is False

    r_opt = automacoes.calcular_retorno(ultima, None, agora=AGORA, tz=TZ, meses=6, optout=True)
    assert r_opt["passou_retorno"] is True and r_opt["pode_disparar"] is False


# ---------------------------------------------------------------------------
# Integração com banco (pula automaticamente sem DATABASE_URL)
# ---------------------------------------------------------------------------
def test_historico_e_disparo_retorno_6_meses(cliente, conn, clinica):  # noqa: F811
    rec = _como(cliente, _usuario(conn, clinic_id=clinica.id, papel="reception"))
    base = f"/api/clinics/{clinica.id}"
    p = S.obter_ou_criar_paciente(conn, clinica.id, "+5516991124578", "Carlos Retorno", "manual")
    pid = str(p["id"])

    # consulta realizada há menos de 6 meses: não libera disparo
    conn.execute(
        """insert into appointments (clinic_id, patient_id, professional_id, service_id, starts_at, ends_at, status, source)
           values (%s, %s, %s, %s, %s, %s, 'realizada', 'recepcao')""",
        (clinica.id, pid, clinica.prof_a, clinica.servico,
         datetime(2026, 8, 1, 9, 0, tzinfo=TZ), datetime(2026, 8, 1, 9, 30, tzinfo=TZ)),
    )
    h1 = rec.get(f"{base}/patients/{pid}/historico-retorno").json()
    assert len(h1["consultas"]) == 1 and h1["passou_retorno"] is False and h1["pode_disparar"] is False
    assert rec.post(f"{base}/patients/{pid}/retorno", json={}).status_code == 409

    # move a última consulta para mais de 6 meses atrás: libera disparo e sinaliza na lista de pacientes
    conn.execute(
        "update appointments set starts_at = %s, ends_at = %s where patient_id = %s",
        (datetime(2026, 4, 15, 9, 0, tzinfo=TZ), datetime(2026, 4, 15, 9, 30, tzinfo=TZ), pid),
    )
    lista = rec.get(f"{base}/patients").json()
    item = next(x for x in lista if x["id"] == pid)
    assert item["retorno_vencido"] is True and item["retorno_em"] == "2026-10-15"

    h2 = rec.get(f"{base}/patients/{pid}/historico-retorno").json()
    assert h2["passou_retorno"] is True and h2["pode_disparar"] is True

    # dispara mensagem de retorno na fila
    r = rec.post(f"{base}/patients/{pid}/retorno", json={"texto": "Oi Carlos, hora do retorno de 6 meses!"})
    assert r.status_code == 201 and r.json()["kind"] == "retorno" and r.json()["status"] == "agendada"
    h3 = rec.get(f"{base}/patients/{pid}/historico-retorno").json()
    assert h3["ultimo_retorno"] is not None and h3["ultimo_retorno"]["status"] == "agendada"
