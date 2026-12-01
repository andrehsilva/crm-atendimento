"""Relatórios em Excel (Etapa 15A — D73–D75): recall, atendimentos, produção e faltas.

Tudo filtrado pela clínica. Valores em R$ são ESTIMADOS pela tabela de preços (o sistema não registra pagamento).
Nenhum relatório traz texto de conversa nem observação clínica.
"""

from datetime import date, datetime, time, timedelta
from io import BytesIO
from uuid import UUID
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.core import relogio

TIPOS = {
    "recall": "Pacientes para chamar de volta",
    "atendimentos": "Atendimentos do período",
    "producao": "Produção por profissional e procedimento",
    "faltas": "Faltas e cancelamentos",
    "pacientes": "Cadastro de pacientes",
    "aniversariantes": "Aniversariantes do mês",
    "assistente": "Desempenho da assistente",
    "tratamentos": "Tratamentos e acompanhamento clínico",
    "conversao": "Funil comercial e origem de contatos",
    "convenios": "Produção por convênio e particular",
    "mensagens": "Comunicação automática e campanhas",
}
SITUACAO_TRATAMENTO = {
    "em_andamento": "Em andamento",
    "aguardando": "Aguardando (exame/protético)",
    "concluido": "Concluído",
    "interrompido": "Interrompido",
}
TIPO_ENVIO = {
    "confirmacao": "Confirmação de agendamento",
    "lembrete": "Lembrete de véspera",
    "remarcacao": "Aviso de remarcação",
    "cancelamento": "Aviso de cancelamento",
    "pos_consulta": "Pós-consulta",
    "tratamento": "Aviso de tratamento",
    "retorno": "Retorno preventivo (recall)",
    "aniversario": "Aniversário",
    "campanha": "Campanha",
}
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
ORIGEM_PACIENTE = {"whatsapp": "WhatsApp", "web": "Site/chat", "manual": "Cadastro manual"}
SITUACAO = {"agendada": "Agendada", "confirmada": "Confirmada", "realizada": "Realizada", "faltou": "Faltou", "cancelada": "Cancelada"}
ORIGEM = {"isis": "Assistente", "recepcao": "Recepção", "paciente_botao": "Paciente"}
DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
REAL = 'R$ #,##0.00'


def seguro(v):
    """Evita "injeção de fórmula": texto vindo de cadastro que comece com = + - @ não vira fórmula no Excel."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _aba(wb: Workbook, titulo: str, cab: list[str], linhas: list[list], formatos: dict[int, str] | None = None) -> None:
    ws = wb.create_sheet(titulo[:31])
    ws.append(cab)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="3F4A5A")
        c.alignment = Alignment(vertical="center")
    for linha in linhas:
        ws.append([seguro(v) for v in linha])
    for col, fmt in (formatos or {}).items():
        for (cel,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            cel.number_format = fmt
    for i, nome in enumerate(cab, start=1):
        maior = max([len(str(nome))] + [len(str(r[i - 1])) for r in linhas[:500] if r[i - 1] is not None])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, maior + 2), 60)
    ws.freeze_panes = "A2"
    if linhas:
        ws.auto_filter.ref = ws.dimensions


def _periodo(de: date, ate: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    return datetime.combine(de, time.min, tz), datetime.combine(ate + timedelta(days=1), time.min, tz)


def _consultas(conn, clinic_id: UUID, de: date, ate: date, tz: ZoneInfo, prof: UUID | None, status: tuple | None = None) -> list[tuple]:
    ini, fim = _periodo(de, ate, tz)
    sql = """select a.starts_at, p.name, p.phone, s.name, pr.name, a.status, a.source, s.price_cents, pr.id, s.id
             from appointments a join patients p on p.id = a.patient_id join services s on s.id = a.service_id
             join professionals pr on pr.id = a.professional_id
             where a.clinic_id = %s and a.starts_at >= %s and a.starts_at < %s"""
    params: list = [clinic_id, ini, fim]
    if prof:
        sql += " and a.professional_id = %s"
        params.append(prof)
    if status:
        sql += " and a.status = any(%s)"
        params.append(list(status))
    return conn.execute(sql + " order by a.starts_at", params).fetchall()


def gerar(conn, clinic_id: UUID, tipo: str, *, de: date, ate: date, prof: UUID | None, meses: int) -> tuple[bytes, str]:
    nome_clinica, tz_nome = conn.execute("select name, timezone from clinics where id = %s", (clinic_id,)).fetchone()
    tz = ZoneInfo(tz_nome)
    wb = Workbook()
    wb.remove(wb.active)
    local = lambda d: d.astimezone(tz).replace(tzinfo=None)  # noqa: E731 — Excel não guarda fuso: mostra a hora da clínica

    if tipo == "recall":
        limite = datetime.now(tz) - timedelta(days=round(meses * 30.44))
        linhas = conn.execute(
            """select p.name, p.phone, u.starts_at, s.name, pr.name
               from patients p
               join lateral (select a.starts_at, a.service_id, a.professional_id from appointments a
                             where a.patient_id = p.id and a.status = 'realizada' order by a.starts_at desc limit 1) u on true
               join services s on s.id = u.service_id join professionals pr on pr.id = u.professional_id
               -- RN-TR-10: o "volta em" do último tratamento concluído vale no lugar dos X meses sem vir
               left join lateral (select t.volta_em from treatments t where t.patient_id = p.id and t.clinic_id = p.clinic_id
                                  and t.status = 'concluido' and t.volta_em is not null
                                  order by t.status_desde desc limit 1) v on true
               where p.clinic_id = %s
                 and (case when v.volta_em is not null then v.volta_em <= %s else u.starts_at < %s end)
                 and not exists (select 1 from appointments f where f.patient_id = p.id
                                 and f.status in ('agendada', 'confirmada') and f.starts_at >= %s)
                 -- tratamento aberto (em andamento ou aguardando) nunca entra no recall
                 and not exists (select 1 from treatments t where t.patient_id = p.id and t.clinic_id = p.clinic_id
                                 and t.status in ('em_andamento', 'aguardando'))
               order by u.starts_at""", (clinic_id, datetime.now(tz).date(), limite, relogio.agora())).fetchall()
        agora = datetime.now(tz)
        _aba(wb, "Chamar de volta", ["Paciente", "Telefone", "Última consulta", "Último procedimento", "Profissional", "Meses sem vir"],
             [[n, f, local(u).date(), s, pr, round((agora - u).days / 30.44, 1)] for n, f, u, s, pr in linhas], {3: "DD/MM/YYYY"})
        filtro = f"Sem consulta realizada há mais de {meses} meses e sem nada marcado"

    elif tipo == "atendimentos":
        c = _consultas(conn, clinic_id, de, ate, tz, prof)
        _aba(wb, "Atendimentos", ["Data", "Hora", "Paciente", "Telefone", "Procedimento", "Profissional", "Situação", "Marcada por", "Valor de tabela"],
             [[local(i).date(), local(i).time(), n, f, s, pr, SITUACAO.get(st, st), ORIGEM.get(o, o), (v or 0) / 100]
              for i, n, f, s, pr, st, o, v, _, _ in c], {1: "DD/MM/YYYY", 2: "HH:MM", 9: REAL})
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    elif tipo == "producao":
        c = _consultas(conn, clinic_id, de, ate, tz, prof)

        def resumo(chave):
            g: dict = {}
            for i, n, f, s, pr, st, o, v, pid, sid in c:
                k = chave(i, s, pr)
                d = g.setdefault(k, {"realizada": 0, "faltou": 0, "cancelada": 0, "valor": 0})
                if st in d:
                    d[st] += 1
                if st == "realizada":
                    d["valor"] += (v or 0) / 100
            linhas = []
            for k, d in g.items():
                base = d["realizada"] + d["faltou"]
                linhas.append([k, d["realizada"], d["faltou"], d["cancelada"], (d["realizada"] / base) if base else None, d["valor"]])
            return sorted(linhas, key=lambda r: str(r[0]))

        cab = ["Realizados", "Faltas", "Cancelados", "Comparecimento", "Valor estimado"]
        fmts = {5: "0%", 6: REAL}
        _aba(wb, "Por profissional", ["Profissional", *cab], resumo(lambda i, s, pr: pr), fmts)
        _aba(wb, "Por procedimento", ["Procedimento", *cab], resumo(lambda i, s, pr: s), fmts)
        _aba(wb, "Por mês", ["Mês", *cab], resumo(lambda i, s, pr: f"{local(i):%Y-%m}"), fmts)
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    elif tipo == "faltas":
        todas = _consultas(conn, clinic_id, de, ate, tz, prof)
        ruins = [r for r in todas if r[5] in ("faltou", "cancelada")]
        _aba(wb, "Lista", ["Data", "Hora", "Paciente", "Telefone", "Procedimento", "Profissional", "Situação"],
             [[local(i).date(), local(i).time(), n, f, s, pr, SITUACAO.get(st, st)] for i, n, f, s, pr, st, *_ in ruins],
             {1: "DD/MM/YYYY", 2: "HH:MM"})

        def taxa(chave, nomes):
            g: dict = {}
            for r in todas:
                if r[5] in ("realizada", "faltou", "cancelada"):
                    d = g.setdefault(chave(r[0]), [0, 0, 0])
                    d[0] += 1
                    d[1] += r[5] == "faltou"
                    d[2] += r[5] == "cancelada"
            return [[nomes(k), t, f, cc, (f / t) if t else None] for k, (t, f, cc) in sorted(g.items())]

        cab = ["Atendimentos", "Faltas", "Cancelamentos", "Taxa de falta"]
        _aba(wb, "Por dia da semana", ["Dia", *cab], taxa(lambda i: local(i).weekday(), lambda k: DIAS[k]), {5: "0%"})
        _aba(wb, "Por horário", ["Horário", *cab], taxa(lambda i: local(i).hour, lambda k: f"{k:02d}h"), {5: "0%"})
        freq: dict = {}
        for r in ruins:
            if r[5] == "faltou":
                freq[(r[1], r[2])] = freq.get((r[1], r[2]), 0) + 1
        _aba(wb, "Quem mais falta", ["Paciente", "Telefone", "Faltas"],
             sorted([[n, f, q] for (n, f), q in freq.items() if q >= 2], key=lambda r: -r[2]))
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"
    elif tipo == "pacientes":
        linhas = conn.execute(
            """select p.name, p.phone, p.birth_date, p.origin, p.created_at,
                      (select min(a.starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada'),
                      (select max(a.starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada'),
                      (select min(a.starts_at) from appointments a where a.patient_id = p.id
                         and a.status in ('agendada', 'confirmada') and a.starts_at >= %s),
                      (select count(*) from appointments a where a.patient_id = p.id and a.status = 'realizada'),
                      pr.name, p.optout_disparos
               from patients p left join professionals pr on pr.id = p.preferred_professional_id
               where p.clinic_id = %s order by p.name nulls last""", (relogio.agora(), clinic_id)).fetchall()
        d = lambda v: local(v).date() if v else None  # noqa: E731
        _aba(wb, "Pacientes", ["Nome", "Telefone", "Nascimento", "Origem", "Cadastrado em", "Primeira consulta", "Última consulta",
                               "Próxima consulta", "Consultas realizadas", "Profissional de referência", "Não recebe mensagens"],
             [[n, f, nasc, ORIGEM_PACIENTE.get(o, o), d(cad), d(pri), d(ult), d(prox), q, pr, "sim" if opt else ""]
              for n, f, nasc, o, cad, pri, ult, prox, q, pr, opt in linhas],
             {3: "DD/MM/YYYY", 5: "DD/MM/YYYY", 6: "DD/MM/YYYY", 7: "DD/MM/YYYY", 8: "DD/MM/YYYY"})
        filtro = "Todos os pacientes cadastrados"

    elif tipo == "aniversariantes":
        mes = de.month
        linhas = conn.execute(
            """select p.name, p.phone, p.birth_date, p.optout_disparos,
                      (select max(a.starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada')
               from patients p where p.clinic_id = %s and p.birth_date is not null and extract(month from p.birth_date) = %s
               order by extract(day from p.birth_date), p.name""", (clinic_id, mes)).fetchall()
        ano = de.year
        _aba(wb, "Aniversariantes", ["Dia", "Nome", "Telefone", "Faz (anos)", "Última consulta", "Não recebe mensagens"],
             [[nasc.day, n, f, ano - nasc.year, local(u).date() if u else None, "sim" if opt else ""]
              for n, f, nasc, opt, u in linhas], {5: "DD/MM/YYYY"})
        filtro = f"Aniversariantes de {MESES[mes - 1]} de {ano}"

    elif tipo == "assistente":
        ini, fim = _periodo(de, ate, tz)
        p = {"c": clinic_id, "i": ini, "f": fim}
        um = lambda sql: conn.execute(sql, p).fetchone()[0]  # noqa: E731
        origem = dict(conn.execute(
            """select source, count(*) from appointments where clinic_id = %(c)s and created_at >= %(i)s and created_at < %(f)s
               group by source""", p).fetchall())
        resumo = [
            ["Conversas com mensagem no período", um("""select count(distinct conversation_id) from messages
                                                      where clinic_id = %(c)s and created_at >= %(i)s and created_at < %(f)s""")],
            ["Mensagens recebidas de pacientes", um("""select count(*) from messages where clinic_id = %(c)s and author = 'paciente'
                                                     and created_at >= %(i)s and created_at < %(f)s""")],
            ["Respostas da assistente", um("""select count(*) from agent_runs where clinic_id = %(c)s and tipo = 'resposta'
                                             and created_at >= %(i)s and created_at < %(f)s""")],
            ["Tempo médio de resposta (s)", um("""select round(avg(latency_ms) / 1000.0, 1) from agent_runs where clinic_id = %(c)s
                                                 and tipo = 'resposta' and created_at >= %(i)s and created_at < %(f)s""")],
            ["Falhas da assistente", um("""select count(*) from agent_runs where clinic_id = %(c)s and error is not null
                                          and tipo <> 'equipe' and created_at >= %(i)s and created_at < %(f)s""")],
            ["Conversas passadas para a equipe", um("""select count(*) from crm_events where clinic_id = %(c)s
                                                       and event = 'aguardando_humano' and created_at >= %(i)s and created_at < %(f)s""")],
            ["Consultas marcadas pela assistente", origem.get("isis", 0)],
            ["Consultas marcadas pela recepção", origem.get("recepcao", 0)],
            ["Consultas marcadas pelo paciente (botão)", origem.get("paciente_botao", 0)],
            ["Áudios transcritos (minutos)", round((um("""select coalesce(sum(audio_segundos), 0) from agent_runs where clinic_id = %(c)s
                                                       and tipo = 'transcricao' and created_at >= %(i)s and created_at < %(f)s""") or 0) / 60, 1)],
            ["Custo estimado da IA (US$)", float(um("""select coalesce(sum(custo_usd), 0) from agent_runs where clinic_id = %(c)s
                                                     and created_at >= %(i)s and created_at < %(f)s""") or 0)],
        ]
        _aba(wb, "Resumo", ["Indicador", "Valor"], resumo)
        por_dia = conn.execute(
            """select (r.created_at at time zone %(tz)s)::date, count(*) filter (where r.tipo = 'resposta'),
                      round(avg(r.latency_ms) filter (where r.tipo = 'resposta') / 1000.0, 1), coalesce(sum(r.custo_usd), 0)::float
               from agent_runs r where r.clinic_id = %(c)s and r.created_at >= %(i)s and r.created_at < %(f)s group by 1 order by 1""",
            {**p, "tz": tz_nome}).fetchall()
        _aba(wb, "Por dia", ["Dia", "Respostas", "Tempo médio (s)", "Custo (US$)"], [list(r) for r in por_dia],
             {1: "DD/MM/YYYY", 4: '"US$" #,##0.0000'})
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    elif tipo == "tratamentos":
        sql_t = """select p.name, p.phone, s.name, pr.name, t.status,
                          (select count(*) from appointments a where a.treatment_id = t.id and a.status = 'realizada'),
                          t.sessoes_previstas, t.intervalo_dias, t.motivo_espera, t.previsao, t.volta_em, t.created_at
                     from treatments t
                     join patients p on p.id = t.patient_id
                     left join services s on s.id = t.service_id
                     left join professionals pr on pr.id = t.professional_id
                    where t.clinic_id = %s"""
        params_t: list = [clinic_id]
        if prof:
            sql_t += " and t.professional_id = %s"
            params_t.append(prof)
        linhas_t = conn.execute(sql_t + " order by (t.status in ('em_andamento', 'aguardando')) desc, t.created_at desc", params_t).fetchall()
        _aba(
            wb,
            "Tratamentos",
            ["Paciente", "Telefone", "Procedimento", "Profissional", "Situação", "Sessões feitas", "Sessões previstas",
             "Intervalo (dias)", "Motivo da espera", "Previsão", "Retorno em", "Aberto em"],
            [[n, f, sv, pr, SITUACAO_TRATAMENTO.get(st, st), feitas, prev_s, interv, mot, prev, volta, local(ab).date() if ab else None]
             for n, f, sv, pr, st, feitas, prev_s, interv, mot, prev, volta, ab in linhas_t],
            {10: "DD/MM/YYYY", 11: "DD/MM/YYYY", 12: "DD/MM/YYYY"},
        )
        contagem_st: dict[str, int] = {}
        for *_, st, _, _, _, _, _, _, _ in linhas_t:
            rot = SITUACAO_TRATAMENTO.get(st, st)
            contagem_st[rot] = contagem_st.get(rot, 0) + 1
        _aba(wb, "Por situação", ["Situação", "Quantidade"], sorted([[k, v] for k, v in contagem_st.items()]))
        filtro = "Todos os tratamentos cadastrados" + (" (filtrado por profissional)" if prof else "")

    elif tipo == "conversao":
        ini, fim = _periodo(de, ate, tz)
        novos = conn.execute(
            """select p.name, p.phone, p.origin, p.created_at, p.crm_stage,
                      (select count(*) from appointments a where a.patient_id = p.id and a.status in ('agendada', 'confirmada', 'realizada')),
                      (select count(*) from appointments a where a.patient_id = p.id and a.status = 'realizada'),
                      (select min(a.starts_at) from appointments a where a.patient_id = p.id
                         and a.status in ('agendada', 'confirmada') and a.starts_at >= %s)
                 from patients p
                where p.clinic_id = %s and p.created_at >= %s and p.created_at < %s
                order by p.created_at desc""",
            (relogio.agora(), clinic_id, ini, fim),
        ).fetchall()
        por_orig: dict[str, list[int]] = {}
        for _, _, orig, _, _, marcou, realizou, _ in novos:
            rot = ORIGEM_PACIENTE.get(orig, orig or "Outro")
            acc = por_orig.setdefault(rot, [0, 0, 0])
            acc[0] += 1
            acc[1] += 1 if marcou > 0 else 0
            acc[2] += 1 if realizou > 0 else 0
        resumo_orig = [
            [k, tot, ag, re_, (ag / tot) if tot else None, (re_ / tot) if tot else None]
            for k, (tot, ag, re_) in sorted(por_orig.items())
        ]
        _aba(wb, "Por origem", ["Origem", "Novos contatos", "Agendaram", "Compareceram", "Taxa de agendamento", "Taxa de comparecimento"],
             resumo_orig, {5: "0%", 6: "0%"})
        _aba(
            wb,
            "Contatos do período",
            ["Nome", "Telefone", "Origem", "Cadastrado em", "Etapa CRM", "Consultas realizadas", "Próxima consulta"],
            [[n, f, ORIGEM_PACIENTE.get(o, o), local(cad).date() if cad else None, st, re_, local(px).date() if px else None]
             for n, f, o, cad, st, _, re_, px in novos],
            {4: "DD/MM/YYYY", 7: "DD/MM/YYYY"},
        )
        filtro = f"Contatos criados de {de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    elif tipo == "convenios":
        ini, fim = _periodo(de, ate, tz)
        sql_cv = """select coalesce(ci.name, case when p.convenio = 'particular' then 'Particular'
                                                   when p.convenio = 'a_definir' then 'A definir'
                                                   else 'Não informado' end) as mod,
                           a.status, s.price_cents
                      from appointments a
                      join patients p on p.id = a.patient_id
                      join services s on s.id = a.service_id
                      left join clinic_insurances ci on ci.id = p.insurance_id
                     where a.clinic_id = %s and a.starts_at >= %s and a.starts_at < %s"""
        params_cv: list = [clinic_id, ini, fim]
        if prof:
            sql_cv += " and a.professional_id = %s"
            params_cv.append(prof)
        rows_cv = conn.execute(sql_cv, params_cv).fetchall()
        grupos_cv: dict[str, dict] = {}
        for mod, st, val in rows_cv:
            g = grupos_cv.setdefault(mod, {"realizada": 0, "faltou": 0, "cancelada": 0, "valor": 0.0})
            if st in g:
                g[st] += 1
            if st == "realizada":
                g["valor"] += (val or 0) / 100.0
        linhas_mod = []
        for mod, g in sorted(grupos_cv.items()):
            base_c = g["realizada"] + g["faltou"]
            linhas_mod.append([mod, g["realizada"], g["faltou"], g["cancelada"], (g["realizada"] / base_c) if base_c else None, g["valor"]])
        _aba(wb, "Por convênio", ["Modalidade / Convênio", "Realizados", "Faltas", "Cancelados", "Comparecimento", "Valor estimado"],
             linhas_mod, {5: "0%", 6: REAL})

        pacs_cv = conn.execute(
            """select p.name, p.phone, case when p.convenio = 'a_definir' then 'a definir' else coalesce(p.convenio, 'não informado') end, ci.name,
                      (select count(*) from appointments a where a.patient_id = p.id and a.status = 'realizada'),
                      (select max(a.starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada')
                 from patients p left join clinic_insurances ci on ci.id = p.insurance_id
                where p.clinic_id = %s and p.archived_at is null order by ci.name nulls last, p.name nulls last""",
            (clinic_id,),
        ).fetchall()
        _aba(wb, "Pacientes", ["Paciente", "Telefone", "Modalidade", "Convênio", "Consultas realizadas", "Última consulta"],
             [[n, f, mod, conv or "—", q, local(ult).date() if ult else None] for n, f, mod, conv, q, ult in pacs_cv],
             {6: "DD/MM/YYYY"})
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    elif tipo == "mensagens":
        ini, fim = _periodo(de, ate, tz)
        rows_m = conn.execute(
            """select kind,
                      count(*) filter (where status in ('enviada', 'entregue', 'lida')),
                      count(*) filter (where status = 'lida'),
                      count(*) filter (where status = 'agendada'),
                      count(*) filter (where status = 'falhou')
                 from outbound_messages
                where clinic_id = %s and created_at >= %s and created_at < %s
                group by kind order by 2 desc, kind""",
            (clinic_id, ini, fim),
        ).fetchall()
        linhas_m = []
        for k, ok_n, lidas, fila_n, falhou_n in rows_m:
            tentadas = ok_n + falhou_n
            linhas_m.append([TIPO_ENVIO.get(k, k), ok_n, lidas, fila_n, falhou_n, (ok_n / tentadas) if tentadas else None])
        _aba(wb, "Disparos por tipo", ["Tipo de mensagem", "Enviadas/Entregues", "Lidas", "Na fila", "Falharam", "Taxa de entrega"],
             linhas_m, {6: "0%"})

        camps = conn.execute(
            """select titulo, publico, enviar_em, status, total
                 from campaigns where clinic_id = %s and created_at >= %s and created_at < %s
                order by enviar_em desc""",
            (clinic_id, ini, fim),
        ).fetchall()
        _aba(wb, "Campanhas", ["Título", "Público", "Programada para", "Situação", "Destinatários"],
             [[tit, str(pub), local(env) if env else None, st, tot] for tit, pub, env, st, tot in camps],
             {3: "DD/MM/YYYY HH:MM"})
        filtro = f"{de:%d/%m/%Y} a {ate:%d/%m/%Y}"

    else:
        raise ValueError("tipo")

    sobre = wb.create_sheet("Sobre", 0)
    for linha in (["Relatório", TIPOS[tipo]], ["Clínica", nome_clinica], ["Filtro", filtro],
                  ["Gerado em", datetime.now(tz).strftime("%d/%m/%Y %H:%M")],
                  ["Observação", "Valores estimados pela tabela de preços dos procedimentos; o sistema não registra pagamentos."]):
        sobre.append([seguro(v) for v in linha])
    sobre.column_dimensions["A"].width, sobre.column_dimensions["B"].width = 14, 90
    for (c,) in sobre.iter_rows(max_col=1):
        c.font = Font(bold=True)
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue(), f"{tipo}-{date.today():%Y-%m-%d}.xlsx"


def resumo_executivo(conn, clinic_id: UUID, *, de: date, ate: date, prof: UUID | None, meses: int = 6) -> dict:
    """KPIs gerenciais em 1 ida ao banco para exibir na abertura da tela de Relatórios (Issue #10)."""
    tz_nome = conn.execute("select timezone from clinics where id = %s", (clinic_id,)).fetchone()[0]
    tz = ZoneInfo(tz_nome)
    ini, fim = _periodo(de, ate, tz)
    agora = relogio.agora().astimezone(tz)
    limite_recall = agora - timedelta(days=round(meses * 30.44))

    filtro_prof = "and a.professional_id = %(prof)s" if prof else ""
    filtro_trat_prof = "and t.professional_id = %(prof)s" if prof else ""
    params = {
        "c": clinic_id,
        "i": ini,
        "f": fim,
        "prof": prof,
        "hoje": agora.date(),
        "lim_rec": limite_recall,
        "agora": relogio.agora(),
        "mes": de.month,
    }
    r = conn.execute(
        f"""select
              (select count(*) from appointments a where a.clinic_id = %(c)s and a.starts_at >= %(i)s and a.starts_at < %(f)s
                 and a.status = 'realizada' {filtro_prof}),
              (select count(*) from appointments a where a.clinic_id = %(c)s and a.starts_at >= %(i)s and a.starts_at < %(f)s
                 and a.status in ('agendada', 'confirmada') {filtro_prof}),
              (select count(*) from appointments a where a.clinic_id = %(c)s and a.starts_at >= %(i)s and a.starts_at < %(f)s
                 and a.status = 'faltou' {filtro_prof}),
              (select count(*) from appointments a where a.clinic_id = %(c)s and a.starts_at >= %(i)s and a.starts_at < %(f)s
                 and a.status = 'cancelada' {filtro_prof}),
              coalesce((select sum(s.price_cents) from appointments a join services s on s.id = a.service_id
                         where a.clinic_id = %(c)s and a.starts_at >= %(i)s and a.starts_at < %(f)s
                           and a.status = 'realizada' {filtro_prof}), 0) / 100.0,
              (select count(*) from patients p where p.clinic_id = %(c)s and p.created_at >= %(i)s and p.created_at < %(f)s),
              (select count(*) from patients p where p.clinic_id = %(c)s and p.created_at >= %(i)s and p.created_at < %(f)s
                 and exists (select 1 from appointments a where a.patient_id = p.id and a.status in ('agendada', 'confirmada', 'realizada'))),
              (select count(*) from treatments t where t.clinic_id = %(c)s and t.status = 'em_andamento' {filtro_trat_prof}),
              (select count(*) from treatments t where t.clinic_id = %(c)s and t.status = 'aguardando' {filtro_trat_prof}),
              (select count(*) from patients p
                 join lateral (select a.starts_at from appointments a where a.patient_id = p.id and a.status = 'realizada'
                               order by a.starts_at desc limit 1) u on true
                 left join lateral (select t.volta_em from treatments t where t.patient_id = p.id and t.clinic_id = p.clinic_id
                                    and t.status = 'concluido' and t.volta_em is not null
                                    order by t.status_desde desc limit 1) v on true
                where p.clinic_id = %(c)s and p.archived_at is null
                  and (case when v.volta_em is not null then v.volta_em <= %(hoje)s else u.starts_at < %(lim_rec)s end)
                  and not exists (select 1 from appointments f where f.patient_id = p.id
                                  and f.status in ('agendada', 'confirmada') and f.starts_at >= %(agora)s)
                  and not exists (select 1 from treatments t where t.patient_id = p.id and t.clinic_id = p.clinic_id
                                  and t.status in ('em_andamento', 'aguardando'))),
              (select count(*) from patients p where p.clinic_id = %(c)s and p.archived_at is null
                 and p.birth_date is not null and extract(month from p.birth_date) = %(mes)s)""",
        params,
    ).fetchone()

    realizadas, marcadas, faltas, canceladas = r[0], r[1], r[2], r[3]
    base_comp = realizadas + faltas
    return {
        "realizadas": realizadas,
        "agendadas_confirmadas": marcadas,
        "faltas": faltas,
        "canceladas": canceladas,
        "taxa_comparecimento_pct": round(realizadas / base_comp * 100, 1) if base_comp else None,
        "receita_estimada_reais": round(float(r[4] or 0), 2),
        "novos_pacientes": r[5],
        "convertidos_no_periodo": r[6],
        "tratamentos_ativos": r[7],
        "tratamentos_aguardando": r[8],
        "recall_pendentes": r[9],
        "aniversariantes_mes": r[10],
    }
