"""Ferramentas consultivas de leitura para o 'Perguntar à assistente' da equipe (Issue #9).

Todas as consultas aqui são estritamente SÓ-LEITURA e filtradas por `clinic_id` no código,
permitindo acessar com segurança dados operacionais que não estavam nas visões SQL iniciais
(como observações internas de pacientes `patient_notes`, histórico recente de conversas,
horários vagos na agenda e diagnóstico gerencial comparativo).
"""

from datetime import date, datetime, time, timedelta
import unicodedata
from uuid import UUID

from psycopg.rows import dict_row

from app.agenda import servico
from app.agenda.erros import AgendaError
from app.core import relogio
from app.painel.avisos import quando

ACENTOS_DE = "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ"
ACENTOS_PARA = "aaaaaeeeeiiiiooooouuuucaaaaaeeeeiiiiooooouuuuc"


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(c) != "Mn"
    ).strip()


def _iso(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def buscar_ficha_paciente(conn, clinica: dict, busca: str) -> dict:
    """Busca paciente por nome (sem depender de acento) ou telefone e traz ficha 360° incluindo observações internas."""
    cid: UUID = clinica["id"]
    tz = clinica["tz"]
    termo = (busca or "").strip()
    if not termo:
        return {"erro": "Informe o nome ou telefone do paciente."}

    digitos = "".join(c for c in termo if c.isdigit())
    alvo_nome = _sem_acento(termo)
    cur = conn.cursor(row_factory=dict_row)

    conds: list[str] = []
    params: list = [cid]
    if alvo_nome:
        conds.append(f"translate(lower(coalesce(p.name, '')), '{ACENTOS_DE}', '{ACENTOS_PARA}') like %s")
        params.append(f"%{alvo_nome}%")
    if len(digitos) >= 4:
        conds.append("regexp_replace(p.phone, '\\D', '', 'g') like %s")
        params.append(f"%{digitos}%")
    if not conds:
        return {"encontrados": 0}

    pacientes = cur.execute(
        f"""select p.id, p.name, p.phone, p.birth_date, p.origin, p.crm_stage, p.last_event,
                   p.last_activity_at, p.convenio, ci.name as nome_convenio,
                   pr.name as profissional_preferido, p.ia_bloqueada,
                   p.archived_at is not null as arquivado, p.optout_disparos,
                   p.drive_url, p.created_at,
                   (select count(*) from patient_notes n where n.clinic_id = p.clinic_id and n.patient_id = p.id) as total_notas
              from patients p
              left join clinic_insurances ci on ci.id = p.insurance_id
              left join professionals pr on pr.id = p.preferred_professional_id
             where p.clinic_id = %s and ({' or '.join(conds)})
             order by (p.archived_at is not null), p.last_activity_at desc nulls last, p.name nulls last
             limit 12""",
        params,
    ).fetchall()

    if not pacientes:
        return {"encontrados": 0, "sugestao": "Tente buscar apenas pelo primeiro nome ou pelos 4 últimos dígitos do telefone."}

    # Se houver correspondência exata de nome (sem acento) ou telefone final, foca nela; se houver vários ambíguos, lista todos
    exatos = [
        p for p in pacientes
        if (alvo_nome and _sem_acento(p["name"] or "") == alvo_nome)
        or (len(digitos) >= 8 and "".join(c for c in p["phone"] if c.isdigit()).endswith(digitos[-8:]))
    ]
    escolhido = exatos[0] if len(exatos) == 1 else (pacientes[0] if len(pacientes) == 1 else None)

    if escolhido is None:
        return {
            "encontrados": len(pacientes),
            "multiplos_pacientes": True,
            "instrucao": "Mais de um cadastro encontrado. Mostre as opções abaixo (com final do telefone e qtd de observações) e confirme qual deles a equipe quer ver, ou se só 1 tiver observações você já pode adiantar.",
            "opcoes": [
                {
                    "id": str(p["id"]),
                    "nome": p["name"] or "(sem nome)",
                    "telefone": p["phone"],
                    "etapa_crm": p["crm_stage"],
                    "observacoes_registradas": p["total_notas"],
                    "arquivado": p["arquivado"],
                }
                for p in pacientes
            ],
        }

    pid = escolhido["id"]
    notas = cur.execute(
        """select author_name as autor, body as texto, created_at, updated_at
             from patient_notes
            where clinic_id = %s and patient_id = %s
            order by created_at desc limit 30""",
        (cid, pid),
    ).fetchall()

    consultas = cur.execute(
        """select a.starts_at, a.status, a.source, a.cancel_reason, s.name as procedimento, pr.name as profissional
             from appointments a
             join services s on s.id = a.service_id
             join professionals pr on pr.id = a.professional_id
            where a.clinic_id = %s and a.patient_id = %s
            order by a.starts_at desc limit 25""",
        (cid, pid),
    ).fetchall()

    tratamentos = cur.execute(
        """select s.name as procedimento, pr.name as profissional, t.status, t.sessoes_previstas,
                  t.intervalo_dias, t.motivo_espera, t.previsao, t.volta_em, t.orientacao
             from treatments t
             left join services s on s.id = t.service_id
             left join professionals pr on pr.id = t.professional_id
            where t.clinic_id = %s and t.patient_id = %s
            order by t.created_at desc limit 10""",
        (cid, pid),
    ).fetchall()

    conversa = cur.execute(
        """select id, channel, status, last_message_at
             from conversations
            where clinic_id = %s and patient_id = %s
            order by last_message_at desc nulls last limit 1""",
        (cid, pid),
    ).fetchone()

    ultimas_msgs = []
    if conversa:
        msgs = cur.execute(
            """select author, content, created_at
                 from messages
                where clinic_id = %s and conversation_id = %s and author <> 'sistema'
                order by created_at desc limit 12""",
            (cid, conversa["id"]),
        ).fetchall()[::-1]
        ultimas_msgs = [
            {"autor": m["author"], "texto": (m["content"] or "")[:400], "quando": quando(m["created_at"], tz)}
            for m in msgs
        ]

    resumo_consultas = {"realizadas": 0, "faltas": 0, "canceladas": 0, "agendadas_ou_confirmadas": 0}
    for c in consultas:
        st = c["status"]
        if st == "realizada":
            resumo_consultas["realizadas"] += 1
        elif st == "faltou":
            resumo_consultas["faltas"] += 1
        elif st == "cancelada":
            resumo_consultas["canceladas"] += 1
        elif st in ("agendada", "confirmada"):
            resumo_consultas["agendadas_ou_confirmadas"] += 1

    return {
        "encontrados": 1,
        "cadastro": {
            "id": str(pid),
            "nome": escolhido["name"],
            "telefone": escolhido["phone"],
            "nascimento": _iso(escolhido["birth_date"]),
            "origem": escolhido["origin"],
            "etapa_crm": escolhido["crm_stage"],
            "ultimo_evento": escolhido["last_event"],
            "tipo_pagamento": escolhido["convenio"],
            "convenio": escolhido["nome_convenio"],
            "profissional_preferido": escolhido["profissional_preferido"],
            "ia_bloqueada": bool(escolhido["ia_bloqueada"]),
            "arquivado": bool(escolhido["arquivado"]),
            "nao_quer_campanhas": bool(escolhido["optout_disparos"]),
            "pasta_drive": escolhido["drive_url"],
            "cadastrado_em": quando(escolhido["created_at"], tz) if escolhido["created_at"] else None,
        },
        "observacoes_internas": [
            {
                "autor": n["autor"],
                "texto": n["texto"],
                "criado_em": quando(n["created_at"], tz),
                "editado": bool(n["updated_at"] and n["created_at"] and (n["updated_at"] - n["created_at"]).total_seconds() > 5),
            }
            for n in notas
        ],
        "resumo_consultas_recentes": resumo_consultas,
        "consultas": [
            {
                "quando": quando(c["starts_at"], tz),
                "procedimento": c["procedimento"],
                "profissional": c["profissional"],
                "situacao": c["status"],
                "marcada_por": c["source"],
                **({"motivo_cancelamento": c["cancel_reason"]} if c["cancel_reason"] else {}),
            }
            for c in consultas
        ],
        "tratamentos": [
            {
                "procedimento": t["procedimento"],
                "profissional": t["profissional"],
                "situacao": t["status"],
                "sessoes_previstas": t["sessoes_previstas"],
                "intervalo_dias": t["intervalo_dias"],
                "motivo_espera": t["motivo_espera"],
                "previsao": _iso(t["previsao"]),
                "volta_em": _iso(t["volta_em"]),
                "orientacao": t["orientacao"],
            }
            for t in tratamentos
        ],
        "conversa_recente": (
            {
                "canal": conversa["channel"],
                "status": conversa["status"],
                "ultimas_mensagens": ultimas_msgs,
            }
            if conversa
            else None
        ),
    }


def listar_conversas_operacionais(conn, clinica: dict, filtro: str = "esperando_equipe") -> dict:
    """Lista conversas aguardando atendimento humano ou ativas recentes da clínica."""
    cid: UUID = clinica["id"]
    tz = clinica["tz"]
    cur = conn.cursor(row_factory=dict_row)
    so_humano = (filtro or "").strip().lower() not in ("todas", "recentes", "ativas")
    cond = "and c.status = 'humano'" if so_humano else ""
    rows = cur.execute(
        f"""select c.id, c.channel, c.status, c.last_message_at, p.name as paciente, p.phone as telefone,
                   p.crm_stage, p.ia_bloqueada,
                   (select m.content from messages m where m.conversation_id = c.id and m.author <> 'sistema'
                    order by m.created_at desc limit 1) as ultima_mensagem,
                   (select m.author from messages m where m.conversation_id = c.id and m.author <> 'sistema'
                    order by m.created_at desc limit 1) as ultimo_autor
              from conversations c
              join patients p on p.id = c.patient_id
             where c.clinic_id = %s and p.archived_at is null {cond}
             order by (c.status = 'humano') desc, c.last_message_at desc nulls last
             limit 20""",
        (cid,),
    ).fetchall()
    return {
        "filtro": "esperando_equipe" if so_humano else "recentes",
        "total_listado": len(rows),
        "conversas": [
            {
                "paciente": r["paciente"] or "(sem nome)",
                "telefone": r["telefone"],
                "canal": r["channel"],
                "status": r["status"],
                "ia_bloqueada": bool(r["ia_bloqueada"]),
                "etapa_crm": r["crm_stage"],
                "ultimo_autor": r["ultimo_autor"],
                "ultima_mensagem": (r["ultima_mensagem"] or "")[:240],
                "quando": quando(r["last_message_at"], tz) if r["last_message_at"] else None,
            }
            for r in rows
        ],
    }


def consultar_agenda_livre(
    conn,
    clinica: dict,
    data_inicio: str,
    data_fim: str | None = None,
    procedimento: str | None = None,
    profissional: str | None = None,
) -> dict:
    """Mostra horários livres e disponibilidade real na agenda nos próximos dias."""
    cid: UUID = clinica["id"]
    tz = clinica["tz"]
    agora = relogio.agora().astimezone(tz)
    try:
        ini = date.fromisoformat(data_inicio[:10])
        fim = date.fromisoformat((data_fim or data_inicio)[:10])
    except ValueError:
        return {"erro": "Use datas no formato AAAA-MM-DD."}
    if fim < ini:
        fim = ini
    if (fim - ini).days > 14:
        fim = ini + timedelta(days=14)

    cur = conn.cursor(row_factory=dict_row)
    servs = cur.execute("select id, name, duration_min from services where clinic_id = %s and active order by name", (cid,)).fetchall()
    if not servs:
        return {"erro": "Nenhum procedimento ativo cadastrado."}

    serv_escolhido = servs[0]
    if procedimento:
        alvo = _sem_acento(procedimento)
        achados = [s for s in servs if alvo in _sem_acento(s["name"])]
        if achados:
            serv_escolhido = achados[0]

    prof_id = None
    if profissional:
        alvo_p = _sem_acento(profissional).replace("dra.", "").replace("dr.", "").strip()
        profs = cur.execute("select id, name from professionals where clinic_id = %s and active", (cid,)).fetchall()
        achados_p = [p for p in profs if alvo_p and alvo_p in _sem_acento(p["name"])]
        if achados_p:
            prof_id = achados_p[0]["id"]

    try:
        slots = servico.horarios_livres(conn, cid, serv_escolhido["id"], ini, fim, professional_id=prof_id, agora=agora, limite=60)
    except AgendaError as e:
        return {"erro": e.mensagem}

    por_dia: dict[str, list[str]] = {}
    for s in slots:
        chave = quando(s["starts_at"], tz).split(" às ")[0]
        hora_txt = f"{s['starts_at'].astimezone(tz):%H:%M} ({s['profissional']})"
        por_dia.setdefault(chave, []).append(hora_txt)

    return {
        "procedimento_base": f"{serv_escolhido['name']} ({serv_escolhido['duration_min']} min)",
        "periodo": f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}",
        "total_horarios_encontrados": len(slots),
        "horarios_por_dia": {k: v[:12] for k, v in por_dia.items()},
    }


def diagnosticar_clinica(conn, clinica: dict, dias: int = 30) -> dict:
    """Panorama gerencial comparativo (período atual vs anterior) para respostas consultivas e estratégicas."""
    cid: UUID = clinica["id"]
    tz = clinica["tz"]
    dias = max(7, min(180, int(dias or 30)))
    agora = relogio.agora().astimezone(tz)
    fim = datetime.combine(agora.date() + timedelta(days=1), time.min, tz)
    ini = fim - timedelta(days=dias)
    ini_ant = ini - timedelta(days=dias)

    def metricas_periodo(a: datetime, b: datetime) -> dict:
        r = conn.execute(
            """select count(*) filter (where a.status = 'realizada') as realizadas,
                      count(*) filter (where a.status in ('agendada', 'confirmada')) as marcadas,
                      count(*) filter (where a.status = 'faltou') as faltas,
                      count(*) filter (where a.status = 'cancelada') as canceladas,
                      coalesce(sum(s.price_cents) filter (where a.status = 'realizada'), 0) / 100.0 as receita_est
                 from appointments a join services s on s.id = a.service_id
                where a.clinic_id = %s and a.starts_at >= %s and a.starts_at < %s""",
            (cid, a, b),
        ).fetchone()
        novos = conn.execute(
            "select count(*) from patients where clinic_id = %s and created_at >= %s and created_at < %s",
            (cid, a, b),
        ).fetchone()[0]
        real, marc, falt, canc, rec = r[0], r[1], r[2], r[3], float(r[4] or 0)
        base_comp = real + falt
        return {
            "realizadas": real,
            "agendadas_confirmadas": marc,
            "faltas": falt,
            "canceladas": canc,
            "taxa_comparecimento_pct": round(real / base_comp * 100, 1) if base_comp else None,
            "receita_estimada_reais": round(rec, 2),
            "novos_cadastros": novos,
        }

    atual = metricas_periodo(ini, fim)
    anterior = metricas_periodo(ini_ant, ini)

    cur = conn.cursor(row_factory=dict_row)
    top_proc = cur.execute(
        """select s.name as procedimento,
                  count(*) filter (where a.status = 'realizada') as realizados,
                  count(*) filter (where a.status = 'faltou') as faltas
             from appointments a join services s on s.id = a.service_id
            where a.clinic_id = %s and a.starts_at >= %s and a.starts_at < %s
            group by s.name order by realizados desc, count(*) desc limit 5""",
        (cid, ini, fim),
    ).fetchall()

    alertas_row = conn.execute(
        """select
             (select count(*) from conversations c join patients p on p.id = c.patient_id
               where c.clinic_id = %(c)s and c.status = 'humano' and p.archived_at is null),
             (select count(*) from treatments where clinic_id = %(c)s and status = 'aguardando'),
             (select count(*) from outbound_messages where clinic_id = %(c)s and status = 'falhou' and created_at >= %(i)s),
             (select count(*) from patients p
               where p.clinic_id = %(c)s and p.archived_at is null
                 and exists (select 1 from appointments a where a.patient_id = p.id and a.status = 'realizada')
                 and (select max(a.starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada') < %(rec)s
                 and not exists (select 1 from appointments f where f.patient_id = p.id
                                 and f.status in ('agendada', 'confirmada') and f.starts_at >= %(ag)s))""",
        {"c": cid, "i": ini, "rec": agora - timedelta(days=183), "ag": agora},
    ).fetchone()

    return {
        "janela_dias": dias,
        "periodo_atual": atual,
        "periodo_anterior": anterior,
        "top_procedimentos": top_proc,
        "oportunidades_e_alertas": {
            "conversas_esperando_equipe": alertas_row[0],
            "tratamentos_aguardando_liberacao": alertas_row[1],
            "mensagens_whatsapp_com_falha_no_periodo": alertas_row[2],
            "pacientes_para_recall_6_meses": alertas_row[3],
        },
    }
