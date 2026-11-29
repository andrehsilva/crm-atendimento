"""Issues #9 e #10 — testes da assistente consultiva interna (ficha + observações) e dos novos relatórios/KPIs."""

from datetime import UTC, date, datetime
from io import BytesIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from app import relatorios as R
from app.consulta_equipe import agente, ferramentas_equipe as FE
from app.ia import ConfigIA

TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------
# Issue #9 — Perguntar à assistente (ficha 360°, observações e modo consultivo)
# ---------------------------------------------------------------------------
def test_instrucoes_da_assistente_interna_expoem_observacoes_e_postura_consultiva():
    clinica = {"id": uuid4(), "name": "Clínica Rodrigues", "timezone": "America/Sao_Paulo", "tz": TZ, "settings": {"segmento": "odontologia"}}
    texto = agente.instrucoes(clinica)
    assert "ficha_paciente" in texto
    assert "panorama_gestao" in texto
    assert "agenda_livre" in texto
    assert "observacoes_internas" in texto
    assert "Não existem: sexo/gênero, endereço, e-mail, CPF, valores pagos de verdade (só preço de tabela), conteúdo das conversas,\nobservações internas" not in texto


def test_buscar_ficha_paciente_traz_observacoes_consultas_e_conversas():
    cid, pid, cvid = uuid4(), uuid4(), uuid4()
    agora = datetime(2026, 11, 29, 15, 0, tzinfo=UTC)

    class CursorFalso:
        def __init__(self):
            self._rows = []
            self._one = None

        def execute(self, sql, params=None):
            s = " ".join(sql.lower().split())
            if "from patients p" in s:
                self._rows = [
                    {
                        "id": pid,
                        "name": "André Rodrigues",
                        "phone": "+5516991122235",
                        "birth_date": date(1990, 5, 10),
                        "origin": "whatsapp",
                        "crm_stage": "confirmado",
                        "last_event": "consulta_confirmada",
                        "last_activity_at": agora,
                        "convenio": "convenio",
                        "nome_convenio": "Unimed",
                        "profissional_preferido": "Dra. Ana",
                        "ia_bloqueada": False,
                        "arquivado": False,
                        "optout_disparos": False,
                        "drive_url": "https://drive.google.com/drive/folders/abc",
                        "created_at": agora,
                        "total_notas": 2,
                    }
                ]
            elif "from patient_notes" in s:
                self._rows = [
                    {"autor": "Recepção", "texto": "Alérgico a dipirona. Prefere horários após 16h.", "created_at": agora, "updated_at": agora},
                ]
            elif "from appointments a" in s:
                self._rows = [
                    {"starts_at": agora, "status": "realizada", "source": "isis", "cancel_reason": None, "procedimento": "Limpeza", "profissional": "Dra. Ana"},
                ]
            elif "from treatments t" in s:
                self._rows = [
                    {"procedimento": "Ortodontia", "profissional": "Dra. Ana", "status": "em_andamento", "sessoes_previstas": 12,
                     "intervalo_dias": 30, "motivo_espera": None, "previsao": None, "volta_em": None, "orientacao": "Manutenção mensal"},
                ]
            elif "from conversations" in s:
                self._one = {"id": cvid, "channel": "whatsapp", "status": "ativa", "last_message_at": agora}
            elif "from messages" in s:
                self._rows = [{"author": "paciente", "content": "Quero confirmar minha consulta", "created_at": agora}]
            return self

        def fetchall(self):
            return self._rows

        def fetchone(self):
            return self._one

    class ConnFalsa:
        def cursor(self, **_):
            return CursorFalso()

    ficha = FE.buscar_ficha_paciente(ConnFalsa(), {"id": cid, "tz": TZ}, "andre")
    assert ficha["encontrados"] == 1
    assert ficha["cadastro"]["nome"] == "André Rodrigues"
    assert ficha["cadastro"]["convenio"] == "Unimed"
    assert len(ficha["observacoes_internas"]) == 1
    assert "Alérgico a dipirona" in ficha["observacoes_internas"][0]["texto"]
    assert ficha["resumo_consultas_recentes"]["realizadas"] == 1
    assert ficha["tratamentos"][0]["procedimento"] == "Ortodontia"
    assert ficha["conversa_recente"]["ultimas_mensagens"][0]["texto"] == "Quero confirmar minha consulta"


def test_agente_equipe_registra_cinco_ferramentas_e_chama_ficha(monkeypatch):
    cid = uuid4()
    clinica = {"id": cid, "name": "Clínica X", "timezone": "America/Sao_Paulo", "tz": TZ, "settings": {}}
    runs_gravados: list[tuple] = []

    class ConnGravacao:
        def execute(self, sql, params=None):
            if "insert into agent_runs" in sql.lower():
                runs_gravados.append(params)
            return self

    ferramentas_recebidas: dict = {}

    class AgenteFalso:
        def __init__(self, tools, **_):
            for f in tools:
                ferramentas_recebidas[f.__name__] = f

        def run(self, _entrada):
            dados = ferramentas_recebidas["ficha_paciente"]("André")
            return type("R", (), {"content": f"Observação encontrada: {dados}"})()

    monkeypatch.setattr(agente, "config_da_clinica", lambda conn, id_: ConfigIA("clinica", "openai", "gpt-4o-mini", "https://api.openai.com/v1", "responses", "sk-x"))
    monkeypatch.setattr(agente.uso_ia, "pausada", lambda conn, id_: False)
    monkeypatch.setattr(agente, "_modelo", lambda ia, cl: object())
    monkeypatch.setattr(agente, "Agent", AgenteFalso)
    monkeypatch.setattr(FE, "buscar_ficha_paciente", lambda conn, cl, busca: {"encontrados": 1, "observacoes_internas": [{"texto": "Paciente VIP"}]})

    saida = agente.responder(ConnGravacao(), object(), clinica, [{"autor": "equipe", "texto": "Quais as observações do André?"}])
    assert {"consultar", "ficha_paciente", "conversas_clinica", "agenda_livre", "panorama_gestao"} <= set(ferramentas_recebidas)
    assert "Paciente VIP" in saida
    assert len(runs_gravados) == 1


# ---------------------------------------------------------------------------
# Issue #10 — Novos relatórios gerenciais em Excel + Resumo executivo
# ---------------------------------------------------------------------------
def test_quatro_novos_relatorios_geram_planilhas_validas():
    cid = uuid4()
    agora = datetime(2026, 11, 20, 14, 0, tzinfo=TZ)

    class ConnRelatorio:
        def execute(self, sql, params=None):
            s = " ".join(sql.lower().split())
            if s.startswith("select name, timezone from clinics"):
                self._rows = [("Clínica Rodrigues", "America/Sao_Paulo")]
            elif "from treatments t" in s:
                self._rows = [
                    ("=Maria()", "+5511999991111", "Implante", "Dra. Ana", "aguardando", 2, 4, 15, "protetico", date(2026, 12, 5), None, agora),
                ]
            elif "from patients p" in s and "p.created_at >=" in s:
                self._rows = [
                    ("João Silva", "+5511988882222", "web", agora, "confirmado", 1, 1, agora),
                    (" Paula Lima", "+5511988883333", "whatsapp", agora, "novo_contato", 0, 0, None),
                ]
            elif "as mod, a.status, s.price_cents" in s:
                self._rows = [
                    ("Particular", "realizada", 25000),
                    ("Unimed", "realizada", 15000),
                    ("Unimed", "faltou", 15000),
                ]
            elif "from patients p left join clinic_insurances" in s:
                self._rows = [("João Silva", "+5511988882222", "particular", None, 3, agora)]
            elif "from outbound_messages" in s:
                self._rows = [("lembrete", 18, 12, 1, 2)]
            elif "from campaigns" in s:
                self._rows = [("Campanha Check-up", "todos", agora, "enviada", 45)]
            else:
                self._rows = []
            return self

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return self._rows

    conn = ConnRelatorio()
    de, ate = date(2026, 11, 1), date(2026, 11, 30)

    # 1) Tratamentos
    wb_trat = load_workbook(BytesIO(R.gerar(conn, cid, "tratamentos", de=de, ate=ate, prof=None, meses=6)[0]))
    assert wb_trat.sheetnames == ["Sobre", "Tratamentos", "Por situação"]
    linha_t = next(wb_trat["Tratamentos"].iter_rows(min_row=2, values_only=True))
    assert linha_t[0] == "'=Maria()" and "Aguardando" in linha_t[4]

    # 2) Conversão de contatos
    wb_conv = load_workbook(BytesIO(R.gerar(conn, cid, "conversao", de=de, ate=ate, prof=None, meses=6)[0]))
    assert wb_conv.sheetnames == ["Sobre", "Por origem", "Contatos do período"]
    origens = {r[0]: r for r in wb_conv["Por origem"].iter_rows(min_row=2, values_only=True)}
    assert origens["Site/chat"][1:4] == (1, 1, 1) and origens["WhatsApp"][1:4] == (1, 0, 0)

    # 3) Convênios x Particular
    wb_planos = load_workbook(BytesIO(R.gerar(conn, cid, "convenios", de=de, ate=ate, prof=None, meses=6)[0]))
    assert wb_planos.sheetnames == ["Sobre", "Por convênio", "Pacientes"]
    mods = {r[0]: r for r in wb_planos["Por convênio"].iter_rows(min_row=2, values_only=True)}
    assert mods["Particular"][5] == 250 and abs(mods["Unimed"][4] - 0.5) < 0.01

    # 4) Mensagens e campanhas
    wb_msgs = load_workbook(BytesIO(R.gerar(conn, cid, "mensagens", de=de, ate=ate, prof=None, meses=6)[0]))
    assert wb_msgs.sheetnames == ["Sobre", "Disparos por tipo", "Campanhas"]
    disp = next(wb_msgs["Disparos por tipo"].iter_rows(min_row=2, values_only=True))
    assert disp[0] == "Lembrete de véspera" and abs(disp[5] - 0.9) < 0.01


def test_resumo_executivo_calcula_taxa_de_presenca_e_receita():
    class ConnResumo:
        def execute(self, sql, params=None):
            if "select timezone from clinics" in sql.lower():
                self._one = ("America/Sao_Paulo",)
            else:
                # realizadas, marcadas, faltas, canceladas, receita, novos, convertidos, trat_ativos, trat_aguard, recall, aniv
                self._one = (18, 5, 2, 3, 3450.5, 12, 9, 7, 2, 14, 4)
            return self

        def fetchone(self):
            return self._one

    r = R.resumo_executivo(ConnResumo(), uuid4(), de=date(2026, 11, 1), ate=date(2026, 11, 30), prof=None, meses=6)
    assert r["realizadas"] == 18
    assert r["taxa_comparecimento_pct"] == 90.0
    assert r["receita_estimada_reais"] == 3450.5
    assert r["novos_pacientes"] == 12 and r["convertidos_no_periodo"] == 9
    assert r["recall_pendentes"] == 14 and r["tratamentos_aguardando"] == 2
