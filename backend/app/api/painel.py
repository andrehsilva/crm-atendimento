"""API do painel da clínica: dashboard, CRM, clientes, mensagens, chat de teste e tempo real.

Login obrigatório (Etapa 7A): o router inteiro passa por `acesso`, que confere a clínica de cada rota.
Exceção proposital: o chat web de TESTE (/api/web/..., D15).
"""

import asyncio
import json
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.agenda import servico
from app.agenda.erros import AgendaError
from app.config import get_settings
from app.auth.acesso import acesso, exigir_admin_clinica, exigir_super_admin
from app.db import get_conn
from app.eventos import avisar, distribuidor
from app import convenios, tratamentos
from app.canais import whatsapp
from app.canais.conexao import isis_pausada_no_whatsapp
from app.core import cache, relogio
from app.mensagens import lembretes
from app.mensagens.agendador import agendador, rodada
from app.painel import chat, crm, historico
from app import aparencia, configuracao_inicial as inicial, ia, segmentos, uso_ia

router = APIRouter(prefix="/api", tags=["painel"], dependencies=[Depends(acesso)])
Conn = psycopg.Connection


def _cur(conn):
    return conn.cursor(row_factory=dict_row)


# ---------------------------------------------------------------------------
# Clínica
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}", summary="Dados da clínica")
def clinica(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    # Etapa 32: pedido em toda tela e quase não muda; qualquer gravação limpa o cache (app/core/cache.py)
    return cache.memo(f"clinica:{clinic_id}", 30, lambda: _dados_da_clinica(conn, clinic_id))


def _dados_da_clinica(conn, clinic_id: UUID) -> dict:
    c = servico.carregar_clinica(conn, clinic_id)
    horario = _cur(conn).execute(
        "select weekday, start_time, end_time from clinic_hours where clinic_id = %s and enabled order by weekday",
        (clinic_id,),
    ).fetchall()
    pausas = _cur(conn).execute(
        "select weekday, start_time, end_time from clinic_breaks where clinic_id = %s", (clinic_id,)
    ).fetchall()
    return {
        "id": c["id"], "name": c["name"], "phone": c["phone"], "slug": c["slug"], "timezone": c["timezone"],
        "address": c["address"], "horario": horario, "pausas": pausas,
        "segmento": segmentos.segmento_de(c["settings"]).codigo, "termos": segmentos.termos(c["settings"]),
        "cor": aparencia.cor_da_clinica(c["settings"]), "logo_versao": aparencia.versao_da_logo(conn, clinic_id),
        "ia_ativa": ia.config_da_clinica(conn, clinic_id) is not None,
        "nome_assistente": (c["settings"] or {}).get("nome_assistente") or "Ísis",
        "pausada_whatsapp": isis_pausada_no_whatsapp(c),  # D79
        # 10C: sem concluir, o painel mostra só os "Primeiros passos"; depois, o que faltar vira aviso (D54)
        "configurada": inicial.concluida(conn, clinic_id), "pendencias": inicial.pendencias(conn, clinic_id),
        "uso_ia": uso_ia.situacao(conn, clinic_id),  # 10B: aviso aos 80%, pausa aos 100%
        "apresentacao": bool(c["apresentacao"]),
        "pergunte_liberado": bool(c["pergunte_liberado"]),  # D121: o admin geral libera por clínica
    }


@router.get("/clinics/{clinic_id}/logo", summary="Logo da clínica (Etapa 9B)")
def logo(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    r = conn.execute("select mime, data from clinic_logos where clinic_id = %s", (clinic_id,)).fetchone()
    if not r:
        return Response(status_code=404)
    return aparencia.resposta_imagem(r[0], bytes(r[1]))


@router.get("/segmentos", summary="Segmentos de negócio disponíveis (Etapa 9)")
def lista_segmentos():
    return segmentos.publico()


# ---------------------------------------------------------------------------
# Dashboard (Q19, 1ª versão)
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/dashboard", summary="Resumo do dia")
def dashboard(clinic_id: UUID, profissional: UUID | None = None, conn: Conn = Depends(get_conn)):
    """`profissional`: só a agenda daquela pessoa (consultas de hoje, confirmadas, pendentes).
    Conversas com a equipe, leads parados, fila de mensagens e aniversariantes continuam da clínica toda."""
    c = servico.carregar_clinica(conn, clinic_id)
    if profissional and not conn.execute("select 1 from professionals where clinic_id = %s and id = %s",
                                         (clinic_id, profissional)).fetchone():
        raise AgendaError("PROFISSIONAL_NAO_ENCONTRADO", "Profissional não encontrado.")
    hoje = datetime.now(c["tz"]).date()
    ini = datetime.combine(hoje, datetime.min.time(), tzinfo=c["tz"])
    consultas = servico.listar(conn, clinic_id, ini, ini + timedelta(days=1), professional_id=profissional)
    parado_horas = 24
    r = conn.execute(
        """select
             (select count(*) from conversations cv join patients p on p.id = cv.patient_id and p.clinic_id = cv.clinic_id
                where cv.clinic_id = %(c)s and cv.status = 'humano'
                  and (not p.ia_bloqueada or (select m.direction from messages m where m.conversation_id = cv.id
                                                and m.clinic_id = cv.clinic_id order by m.created_at desc limit 1) = 'in')),
             (select count(*) from patients where clinic_id = %(c)s and crm_stage = 'novo_contato'
                and archived_at is null and last_activity_at < now() - make_interval(hours => %(h)s)),
             (select count(*) from outbound_messages where clinic_id = %(c)s and status = 'agendada')""",
        {"c": clinic_id, "h": parado_horas},
    ).fetchone()
    # Listas por trás de cada indicador (o painel mostra ao clicar no card)
    esperando = _cur(conn).execute(
        """select p.id, p.name, p.phone, cv.channel, cv.last_message_at,
                  (select m.content from messages m where m.conversation_id = cv.id and m.clinic_id = cv.clinic_id
                   order by m.created_at desc limit 1) as ultima_mensagem
           from conversations cv join patients p on p.id = cv.patient_id and p.clinic_id = cv.clinic_id
           where cv.clinic_id = %s and cv.status = 'humano'
             and (not p.ia_bloqueada or (select m.direction from messages m where m.conversation_id = cv.id
                                           and m.clinic_id = cv.clinic_id order by m.created_at desc limit 1) = 'in')
           order by cv.last_message_at limit 50""",
        (clinic_id,),
    ).fetchall()
    parados = _cur(conn).execute(
        """select id, name, phone, last_event, last_activity_at from patients
           where clinic_id = %s and crm_stage = 'novo_contato' and archived_at is null
             and last_activity_at < now() - make_interval(hours => %s)
           order by last_activity_at limit 50""",
        (clinic_id, parado_horas),
    ).fetchall()
    fila = _cur(conn).execute(
        """select o.id, o.kind, o.body, o.scheduled_for, o.attempts, o.error, p.name as paciente, p.phone
           from outbound_messages o join patients p on p.id = o.patient_id and p.clinic_id = o.clinic_id
           where o.clinic_id = %s and o.status = 'agendada' order by o.scheduled_for limit 50""",
        (clinic_id,),
    ).fetchall()
    aniversariantes = _cur(conn).execute(
        """select id, name, phone from patients where clinic_id = %s and birth_date is not null
           and extract(month from birth_date) = %s and extract(day from birth_date) = %s order by name""",
        (clinic_id, hoje.month, hoje.day),
    ).fetchall()
    return {
        "hoje": hoje,
        "consultas_hoje": consultas,
        "confirmadas": sum(1 for x in consultas if x["status"] in ("confirmada", "realizada")),
        "pendentes": sum(1 for x in consultas if x["status"] == "agendada"),
        "precisando_humano": r[0],
        "leads_parados": r[1],
        "mensagens_na_fila": r[2],
        "esperando": esperando,
        "parados": parados,
        "fila": fila,
        "aniversariantes": aniversariantes,
    }


# ---------------------------------------------------------------------------
# CRM (kanban)
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/kanban", summary="Cards do CRM por coluna")
def kanban(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    cards = _cur(conn).execute(
        """select p.id, p.name, p.phone, p.crm_stage, p.stage_changed_at, p.last_event, p.last_activity_at, p.created_at,
                  p.ia_bloqueada,
                  coalesce(bool_or(cv.status = 'humano'), false) as atendimento_manual,
                  (select count(*) from appointments a where a.patient_id = p.id and a.status = 'realizada') > 0 as recorrente,
                  prox.id as consulta_id, prox.starts_at as proxima_consulta, prox.procedimento,
                  (select (extract(epoch from f.updated_at) * 1000)::bigint from patient_photos f where f.patient_id = p.id) as foto_versao
           from patients p
           left join conversations cv on cv.patient_id = p.id
           left join lateral (
             select a.id, a.starts_at, s.name as procedimento from appointments a join services s on s.id = a.service_id
             where a.patient_id = p.id and a.status in ('agendada', 'confirmada') and a.starts_at > %s
             order by a.starts_at limit 1
           ) prox on true
           where p.clinic_id = %s and p.archived_at is null
           group by p.id, prox.id, prox.starts_at, prox.procedimento
           order by p.last_activity_at desc""",
        (relogio.agora(), clinic_id),
    ).fetchall()
    _com_tags(conn, clinic_id, cards)
    return {"colunas": list(crm.ETAPAS), "cards": cards}


def _com_tags(conn, clinic_id: UUID, linhas: list[dict]) -> list[dict]:
    """Etapa 21 (RN-TR-11, D90): tags automáticas — Novo · Recorrente · Em tratamento · Aguardando."""
    t = tratamentos.tags(conn, clinic_id, [x["id"] for x in linhas])
    for x in linhas:
        x["tags"] = t.get(x["id"], [])
    return linhas


class MudancaEtapa(BaseModel):
    etapa: Literal["novo_contato", "agendado", "confirmado", "cancelado"]


@router.post("/clinics/{clinic_id}/patients/{patient_id}/stage", summary="Mover card (sem mexer em consulta)")
def mover_card(clinic_id: UUID, patient_id: UUID, body: MudancaEtapa, conn: Conn = Depends(get_conn)):
    """RN-PN-05: só para movimentos simples. Agendar/confirmar/cancelar passam pelas rotas de consulta."""
    servico.carregar_clinica(conn, clinic_id)
    if not conn.execute("select 1 from patients where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone():
        raise AgendaError("DADOS_INVALIDOS", "Paciente não encontrado.")
    crm.registrar(conn, clinic_id, patient_id, "movido_manualmente", "recepcao", body.etapa)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Leads / Clientes
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/patients", summary="Pacientes e contatos")
def pacientes(clinic_id: UUID, busca: str | None = None, arquivados: bool = False, blacklist: bool = False,
              conn: Conn = Depends(get_conn)):
    clinica = servico.carregar_clinica(conn, clinic_id)
    agora = relogio.agora()
    meses = int(automacoes.config(clinica["settings"])["retorno_meses"] or 6)
    sql = """select p.id, p.name, p.phone, p.birth_date, p.origin, p.crm_stage, p.created_at, p.drive_url,
                    p.convenio, p.insurance_id, p.archived_at as arquivado_em, p.ia_bloqueada, p.optout_disparos,
                    exists(select 1 from appointments a where a.patient_id = p.id) as tem_consultas,
                    (select count(*) from patient_notes n where n.patient_id = p.id) as notas,
                    pr.name as dentista_referencia,
                    (select max(starts_at) from appointments a where a.patient_id = p.id and a.status = 'realizada') as ultima_consulta,
                    (select min(starts_at) from appointments a where a.patient_id = p.id
                       and a.status in ('agendada','confirmada') and a.starts_at > %s) as proxima_consulta,
                    (select (extract(epoch from f.updated_at) * 1000)::bigint from patient_photos f where f.patient_id = p.id) as foto_versao
             from patients p left join professionals pr on pr.id = p.preferred_professional_id
             where p.clinic_id = %s"""
    # Etapa 29 (D112): arquivados ficam fora da lista; o filtro "arquivados" mostra só eles
    sql += " and p.archived_at is not null" if arquivados else " and p.archived_at is null"
    if blacklist:
        sql += " and p.ia_bloqueada"
    params: list = [agora, clinic_id]
    if busca:
        sql += " and (p.name ilike %s or p.phone like %s)"
        params += [f"%{busca}%", f"%{''.join(ch for ch in busca if ch.isdigit()) or busca}%"]
    linhas = _com_tags(conn, clinic_id, _cur(conn).execute(sql + " order by p.name nulls last limit 500", params).fetchall())
    for x in linhas:
        calc = automacoes.calcular_retorno(
            x["ultima_consulta"], x["proxima_consulta"], agora=agora, tz=clinica["tz"],
            meses=meses, optout=bool(x.pop("optout_disparos", False)),
        )
        x["retorno_em"] = calc["data_retorno"]
        x["retorno_vencido"] = calc["pode_disparar"]
    return linhas


def _dados_retorno_paciente(conn, clinica: dict, patient_id: UUID):
    agora = relogio.agora()
    p = _cur(conn).execute(
        "select id, name, phone, optout_disparos from patients where clinic_id = %s and id = %s",
        (clinica["id"], patient_id),
    ).fetchone()
    if not p:
        raise AgendaError("DADOS_INVALIDOS", "Paciente não encontrado.")
    consultas = _cur(conn).execute(
        """select a.id, a.starts_at, a.ends_at, a.status, a.cancel_reason,
                  s.name as procedimento, pr.name as profissional
           from appointments a
           join services s on s.id = a.service_id
           join professionals pr on pr.id = a.professional_id
           where a.clinic_id = %s and a.patient_id = %s
           order by a.starts_at desc""",
        (clinica["id"], patient_id),
    ).fetchall()
    ultima = next((c["starts_at"] for c in consultas if c["status"] == "realizada"), None)
    futuras = [c["starts_at"] for c in consultas if c["status"] in ("agendada", "confirmada") and c["starts_at"] > agora]
    proxima = min(futuras) if futuras else None
    cfg = automacoes.config(clinica["settings"])
    meses = int(cfg["retorno_meses"] or 6)
    calc = automacoes.calcular_retorno(
        ultima, proxima, agora=agora, tz=clinica["tz"], meses=meses, optout=bool(p["optout_disparos"]),
    )
    return p, consultas, cfg, calc, agora


@router.get("/clinics/{clinic_id}/patients/{patient_id}/historico-retorno", summary="Datas do cliente e cálculo de retorno (6 meses)")
def historico_retorno(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    clinica = servico.carregar_clinica(conn, clinic_id)
    p, consultas, cfg, calc, _ = _dados_retorno_paciente(conn, clinica, patient_id)
    ultimo = _cur(conn).execute(
        """select id, status, scheduled_for, sent_at, created_at from outbound_messages
           where clinic_id = %s and patient_id = %s and kind = 'retorno'
           order by created_at desc limit 1""",
        (clinic_id, patient_id),
    ).fetchone()
    return {
        **calc,
        "optout_disparos": bool(p["optout_disparos"]),
        "mensagem_sugerida": automacoes.montar(cfg["retorno_texto"], p["name"], clinica["name"]),
        "ultimo_retorno": (
            {"id": ultimo["id"], "status": ultimo["status"], "quando": ultimo["sent_at"] or ultimo["scheduled_for"]}
            if ultimo else None
        ),
        "consultas": consultas,
    }


class DisparoRetorno(BaseModel):
    texto: str | None = Field(None, min_length=1, max_length=1000)


@router.post("/clinics/{clinic_id}/patients/{patient_id}/retorno", status_code=201, summary="Disparar mensagem chamando o cliente para voltar")
def disparar_retorno(clinic_id: UUID, patient_id: UUID, body: DisparoRetorno | None = None, conn: Conn = Depends(get_conn)):
    clinica = servico.carregar_clinica(conn, clinic_id)
    p, _, cfg, calc, agora = _dados_retorno_paciente(conn, clinica, patient_id)
    if p["optout_disparos"]:
        raise AgendaError("STATUS_INVALIDO", "Este contato pediu para não receber mensagens de disparo (PARAR).")
    if not calc["ultima_consulta"]:
        raise AgendaError("STATUS_INVALIDO", "Este contato ainda não tem atendimento realizado para calcular o retorno.")
    if not calc["passou_retorno"]:
        raise AgendaError("STATUS_INVALIDO", f"Ainda não completou {calc['retorno_meses']} meses desde o último atendimento.")
    if calc["proxima_consulta"]:
        raise AgendaError("STATUS_INVALIDO", "Este contato já tem atendimento futuro marcado.")
    texto = (body.texto.strip() if body and body.texto and body.texto.strip() else automacoes.montar(cfg["retorno_texto"], p["name"], clinica["name"]))
    o = _cur(conn).execute(
        """insert into outbound_messages (clinic_id, patient_id, kind, body, scheduled_for)
           values (%s, %s, 'retorno', %s, %s)
           returning id, kind, status, scheduled_for, body""",
        (clinic_id, patient_id, texto, agora),
    ).fetchone()
    avisar(conn, clinic_id, "mensagens")
    avisar(conn, clinic_id, "crm", patient_id)
    return o


class EdicaoPaciente(BaseModel):
    name: str | None = Field(None, max_length=200)
    birth_date: date | None = None
    convenio: Literal["particular", "convenio"] | None = None  # Etapa 22 (D94); null = não informado
    insurance_id: UUID | None = None
    ia_bloqueada: bool | None = None  # Issue #4: blacklist da IA


class NovoBloqueioIA(BaseModel):
    telefone: str = Field(min_length=8, max_length=30)
    nome: str | None = Field(None, max_length=200)


@router.post("/clinics/{clinic_id}/patients/blacklist", status_code=201, summary="Adicionar número à blacklist da IA")
def bloquear_numero_ia(clinic_id: UUID, body: NovoBloqueioIA, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    p = servico.obter_ou_criar_paciente(conn, clinic_id, body.telefone, body.nome, origem="manual")
    p = _cur(conn).execute(
        """update patients set ia_bloqueada = true, archived_at = null
           where clinic_id = %s and id = %s
           returning id, name, phone, ia_bloqueada""",
        (clinic_id, p["id"]),
    ).fetchone()
    conn.execute(
        "update conversations set status = 'humano' where clinic_id = %s and patient_id = %s and status = 'ativa'",
        (clinic_id, p["id"]),
    )
    avisar(conn, clinic_id, "crm", p["id"])
    avisar(conn, clinic_id, "conversa", p["id"])
    return p


@router.patch("/clinics/{clinic_id}/patients/{patient_id}", summary="Editar paciente")
def editar_paciente(clinic_id: UUID, patient_id: UUID, body: EdicaoPaciente, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    campos = body.model_dump(exclude_unset=True)
    if campos.get("ia_bloqueada") is None:
        campos.pop("ia_bloqueada", None)
    if not campos:
        raise AgendaError("DADOS_INVALIDOS", "Nada para alterar.")
    antes = conn.execute("select ia_bloqueada from patients where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone()
    if not antes:
        raise AgendaError("DADOS_INVALIDOS", "Paciente não encontrado.")
    era_bloqueada = bool(antes[0])
    if "convenio" in campos or "insurance_id" in campos:  # validado à parte: o convênio precisa ser desta clínica
        convenios.editar_paciente(conn, clinic_id, patient_id, campos.pop("convenio", None), campos.pop("insurance_id", None))
        if not campos:
            avisar(conn, clinic_id, "crm", patient_id)
            return _cur(conn).execute("select id, name, phone, birth_date, convenio, insurance_id, ia_bloqueada from patients "
                                      "where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone()
    bloqueio = campos.get("ia_bloqueada") if "ia_bloqueada" in campos else None
    sets = ", ".join(f"{k} = %s" for k in campos)  # chaves vêm do modelo, não do usuário
    p = _cur(conn).execute(
        f"update patients set {sets} where clinic_id = %s and id = %s "
        "returning id, name, phone, birth_date, convenio, insurance_id, ia_bloqueada",
        [*campos.values(), clinic_id, patient_id],
    ).fetchone()
    if bloqueio is True and not era_bloqueada:
        conn.execute(
            "update conversations set status = 'humano' where clinic_id = %s and patient_id = %s and status = 'ativa'",
            (clinic_id, patient_id),
        )
        avisar(conn, clinic_id, "conversa", patient_id)
    elif bloqueio is False and era_bloqueada:
        conn.execute(
            "update conversations set status = 'ativa' where clinic_id = %s and patient_id = %s and status = 'humano'",
            (clinic_id, patient_id),
        )
        avisar(conn, clinic_id, "conversa", patient_id)
    avisar(conn, clinic_id, "crm", patient_id)
    return p


@router.post("/clinics/{clinic_id}/patients/{patient_id}/arquivar", summary="Arquivar contato (D112, toda a equipe)")
def arquivar_paciente(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    _paciente_da_clinica(conn, clinic_id, patient_id)
    n = conn.execute("""select count(*) from appointments where clinic_id = %s and patient_id = %s
                        and status in ('agendada', 'confirmada') and starts_at > %s""",
                     (clinic_id, patient_id, relogio.agora())).fetchone()[0]
    if n:  # mesmo cuidado do D111: nada marcado some da vista da equipe
        raise AgendaError("TEM_CONSULTAS_FUTURAS", f"Este contato tem {n} consulta(s) marcada(s): não dá para arquivar.")
    conn.execute("update patients set archived_at = now() where clinic_id = %s and id = %s", (clinic_id, patient_id))
    avisar(conn, clinic_id, "crm", patient_id)
    return {"ok": True}


@router.post("/clinics/{clinic_id}/patients/{patient_id}/desarquivar", summary="Trazer o contato de volta às listas")
def desarquivar_paciente(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    _paciente_da_clinica(conn, clinic_id, patient_id)
    conn.execute("update patients set archived_at = null where clinic_id = %s and id = %s", (clinic_id, patient_id))
    avisar(conn, clinic_id, "crm", patient_id)
    return {"ok": True}


@router.delete("/clinics/{clinic_id}/patients/{patient_id}", summary="Excluir de vez (D112/D114: só admin, só sem consultas)")
def excluir_paciente(clinic_id: UUID, patient_id: UUID, request: Request, conn: Conn = Depends(get_conn)):
    exigir_admin_clinica(request, clinic_id)
    servico.carregar_clinica(conn, clinic_id)
    _paciente_da_clinica(conn, clinic_id, patient_id)
    if conn.execute("select 1 from appointments where clinic_id = %s and patient_id = %s limit 1",
                    (clinic_id, patient_id)).fetchone():
        raise AgendaError("STATUS_INVALIDO", "Este contato já teve consulta: dá para arquivar, mas não excluir.")
    # conversa, mensagens, fila, notas, foto, tratamentos e eventos do CRM vão junto (on delete cascade)
    conn.execute("delete from patients where clinic_id = %s and id = %s", (clinic_id, patient_id))
    avisar(conn, clinic_id, "crm", patient_id)
    return {"ok": True}


def _paciente_da_clinica(conn, clinic_id: UUID, patient_id: UUID) -> None:
    if not conn.execute("select 1 from patients where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone():
        raise AgendaError("DADOS_INVALIDOS", "Paciente não encontrado.")


@router.get("/clinics/{clinic_id}/patients/{patient_id}/foto", summary="Foto do lead/cliente (Etapa 9B)")
def foto_paciente(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    r = conn.execute("select mime, data from patient_photos where clinic_id = %s and patient_id = %s",
                     (clinic_id, patient_id)).fetchone()
    if not r:
        return Response(status_code=404)
    return aparencia.resposta_imagem(r[0], bytes(r[1]))


@router.put("/clinics/{clinic_id}/patients/{patient_id}/foto", summary="Enviar foto do lead/cliente (corpo = imagem)")
async def enviar_foto_paciente(clinic_id: UUID, patient_id: UUID, request: Request, conn: Conn = Depends(get_conn)):
    dados, mime = await aparencia.ler_imagem(request)
    _paciente_da_clinica(conn, clinic_id, patient_id)
    conn.execute(
        """insert into patient_photos (patient_id, clinic_id, mime, data) values (%s, %s, %s, %s)
           on conflict (patient_id) do update set mime = excluded.mime, data = excluded.data, updated_at = now()""",
        (patient_id, clinic_id, mime, dados))
    avisar(conn, clinic_id, "crm", patient_id)
    return {"foto_versao": aparencia.versao_da_foto_paciente(conn, patient_id)}


@router.delete("/clinics/{clinic_id}/patients/{patient_id}/foto", summary="Remover foto do lead/cliente")
def remover_foto_paciente(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    _paciente_da_clinica(conn, clinic_id, patient_id)
    conn.execute("delete from patient_photos where clinic_id = %s and patient_id = %s", (clinic_id, patient_id))
    avisar(conn, clinic_id, "crm", patient_id)
    return {"foto_versao": None}


# ---------------------------------------------------------------------------
# Mensagens enviadas (fila de saída)
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/outbound", summary="Mensagens automáticas (fila e enviadas)")
def mensagens(clinic_id: UUID, tipo: str | None = None, status: str | None = None, limite: int = 100,
              dias: int | None = None, paciente: UUID | None = None, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    if dias is not None or paciente:  # Etapa 35 (D130): por período (fila sempre aparece) ou tudo de um cliente
        return historico.listar(conn, clinic_id, agora=relogio.agora(), dias=dias or 7, patient_id=paciente, tipo=tipo)
    sql ="""select o.id, o.kind, o.channel, o.body, o.status, o.scheduled_for, o.sent_at, o.created_at, o.error,
                    p.name as paciente, p.phone as telefone, o.appointment_id
             from outbound_messages o join patients p on p.id = o.patient_id where o.clinic_id = %s"""
    params: list = [clinic_id]
    if tipo:
        sql += " and o.kind = %s"
        params.append(tipo)
    if status:
        sql += " and o.status = %s"
        params.append(status)
    return _cur(conn).execute(sql + " order by o.created_at desc limit %s", [*params, min(limite, 500)]).fetchall()


@router.get("/clinics/{clinic_id}/outbound/disparos", summary="Resumo das campanhas e aniversários do período")
def disparos(clinic_id: UUID, dias: int = 7, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    return historico.resumo(conn, clinic_id, agora=relogio.agora(), dias=dias)


# ---------------------------------------------------------------------------
# Tempo real (SSE)
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/events", summary="Eventos em tempo real (Server-Sent Events)")
async def eventos(clinic_id: UUID, request: Request):
    chave = str(clinic_id)
    fila = distribuidor.inscrever(chave)

    async def fluxo():
        try:
            yield "retry: 3000\n\n"
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(fila.get(), timeout=15)
                    yield f"data: {json.dumps(ev)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"  # mantém a conexão viva
        finally:
            distribuidor.desinscrever(chave, fila)

    return StreamingResponse(fluxo(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Conversas e atendimento humano (RN-AT-06)
# ---------------------------------------------------------------------------
@router.get("/clinics/{clinic_id}/patients/{patient_id}/conversation", summary="Conversa do paciente (histórico)")
def conversa_do_paciente(clinic_id: UUID, patient_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    p = conn.execute("select ia_bloqueada from patients where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone()
    ia_bloqueada = bool(p[0]) if p else False
    c = _cur(conn).execute(
        """select id, channel, status, last_message_at from conversations
           where clinic_id = %s and patient_id = %s order by last_message_at desc limit 1""",
        (clinic_id, patient_id),
    ).fetchone()
    if not c:
        return {"conversa": None, "mensagens": [], "ia_bloqueada": ia_bloqueada}
    return {"conversa": c, "mensagens": chat.historico(conn, c["id"], limite=200), "ia_bloqueada": ia_bloqueada}


def _mudar_atendimento(conn, clinic_id: UUID, conversa_id: UUID, status: str, evento: str) -> dict:
    c = _cur(conn).execute(
        "update conversations set status = %s where clinic_id = %s and id = %s returning id, patient_id, status",
        (status, clinic_id, conversa_id),
    ).fetchone()
    if not c:
        raise AgendaError("DADOS_INVALIDOS", "Conversa não encontrada.")
    crm.registrar(conn, clinic_id, c["patient_id"], evento, "recepcao")
    avisar(conn, clinic_id, "conversa", conversa_id)
    return c


@router.post("/clinics/{clinic_id}/conversations/{conversa_id}/takeover", summary="Equipe assume (Ísis pausa)")
def assumir(clinic_id: UUID, conversa_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    return _mudar_atendimento(conn, clinic_id, conversa_id, "humano", "atendimento_manual")


@router.post("/clinics/{clinic_id}/conversations/{conversa_id}/release", summary="Devolver para a Ísis")
def devolver(clinic_id: UUID, conversa_id: UUID, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    if ia.config_da_clinica(conn, clinic_id) is None:
        raise AgendaError("IA_DESLIGADA", "A assistente está desligada (a clínica ainda não tem chave de IA). "
                                          "Cadastre em Configurações › Assistente.")
    if uso_ia.pausada(conn, clinic_id):
        raise AgendaError("IA_DESLIGADA", "A assistente está pausada: o teto de gasto do mês foi atingido. "
                                          "Aumente o teto em Configurações › Uso da IA.")
    row = conn.execute(
        """select cv.channel, p.ia_bloqueada
           from conversations cv join patients p on p.id = cv.patient_id and p.clinic_id = cv.clinic_id
           where cv.clinic_id = %s and cv.id = %s""",
        (clinic_id, conversa_id),
    ).fetchone()
    if row and row[1]:
        raise AgendaError("IA_BLOQUEADA", "Este contato está na blacklist da IA. Remova da blacklist em Clientes para devolver para a assistente.")
    if row and row[0] == "whatsapp" and isis_pausada_no_whatsapp(servico.carregar_clinica(conn, clinic_id)):
        raise AgendaError("IA_DESLIGADA", "A assistente está pausada no WhatsApp. Retome em Configurações › Canais.")
    return _mudar_atendimento(conn, clinic_id, conversa_id, "ativa", "devolvido_para_isis")


class RespostaEquipe(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


@router.post("/clinics/{clinic_id}/conversations/{conversa_id}/reply", summary="Equipe responde ao paciente")
def responder_paciente(clinic_id: UUID, conversa_id: UUID, body: RespostaEquipe, conn: Conn = Depends(get_conn)):
    servico.carregar_clinica(conn, clinic_id)
    c = _cur(conn).execute(
        "select id, patient_id, status, channel, external_chat_id from conversations where clinic_id = %s and id = %s",
        (clinic_id, conversa_id),
    ).fetchone()
    if not c:
        raise AgendaError("DADOS_INVALIDOS", "Conversa não encontrada.")
    if c["status"] != "humano":  # responder manualmente pausa a Ísis, para as duas não falarem juntas
        conn.execute("update conversations set status = 'humano' where id = %s", (conversa_id,))
    texto = body.texto.strip()
    # WhatsApp: envia primeiro; se falhar, nada é gravado e a recepção vê o erro (Etapa 5)
    id_ext = whatsapp.enviar_da_equipe(conn, clinic_id, c, texto) if c["channel"] == "whatsapp" else None
    m = _cur(conn).execute(
        """insert into messages (clinic_id, conversation_id, direction, author, content, external_id)
           values (%s, %s, 'out', 'recepcao', %s, %s) returning id, direction, author, content, created_at""",
        (clinic_id, conversa_id, texto, id_ext),
    ).fetchone()
    conn.execute("update conversations set last_message_at = now() where id = %s", (conversa_id,))
    crm.registrar(conn, clinic_id, c["patient_id"], "recepcao_respondeu", "recepcao")
    avisar(conn, clinic_id, "conversa", conversa_id)
    return m


@router.post("/clinics/{clinic_id}/patients/{patient_id}/conversation/start",
             summary="Equipe inicia a conversa pelo WhatsApp (paciente que ainda não escreveu)")
def iniciar_conversa(clinic_id: UUID, patient_id: UUID, body: RespostaEquipe, conn: Conn = Depends(get_conn)):
    """A Ísis só responde; puxar conversa é da equipe. A conversa já começa em atendimento manual
    (a equipe devolve para a Ísis quando quiser)."""
    from app.mensagens.envio import lista_de_teste

    servico.carregar_clinica(conn, clinic_id)
    p = conn.execute("select phone from patients where clinic_id = %s and id = %s", (clinic_id, patient_id)).fetchone()
    if not p:
        raise AgendaError("DADOS_INVALIDOS", "Paciente não encontrado.")
    permitidos = lista_de_teste(get_settings())
    if permitidos is not None and p[0] not in permitidos:  # mesmo cuidado das mensagens automáticas
        raise AgendaError("DADOS_INVALIDOS", "Modo de teste: este telefone não está em ENVIO_SOMENTE_PARA.")
    cv = chat._conversa(conn, clinic_id, patient_id, "whatsapp")
    if not cv.get("external_chat_id"):
        conn.execute("update conversations set external_chat_id = %s where id = %s", (f"{p[0].lstrip('+')}@c.us", cv["id"]))
    return responder_paciente(clinic_id, cv["id"], body, conn)


def _chat_teste() -> None:
    """D15: o chat web é só para TESTE (qualquer um digita qualquer telefone). Em produção fica desligado."""
    if not get_settings().chat_teste_liberado:
        raise HTTPException(404, "Não encontrado")


@router.get("/web/{slug}/history", summary="Chat de teste: histórico (o paciente vê respostas da equipe)",
            dependencies=[Depends(_chat_teste)])
def chat_historico(slug: str, telefone: str, conn: Conn = Depends(get_conn)):
    clin = chat.clinica_por_slug(conn, slug)
    p = servico.buscar_paciente(conn, clin["id"], telefone)
    if not p:
        return []
    c = conn.execute("select id from conversations where clinic_id = %s and patient_id = %s and channel = 'web'",
                     (clin["id"], p["id"])).fetchone()
    return chat.historico(conn, c[0]) if c else []


# ---------------------------------------------------------------------------
# Chat web de teste (D15)
# ---------------------------------------------------------------------------
class InicioChat(BaseModel):
    telefone: str = Field(max_length=30)
    nome: str | None = Field(None, max_length=200)


class MensagemChat(BaseModel):
    telefone: str = Field(max_length=30)
    texto: str = Field(min_length=1, max_length=2000)


@router.post("/web/{slug}/session", summary="Chat de teste: entrar com o telefone", dependencies=[Depends(_chat_teste)])
def chat_inicio(slug: str, body: InicioChat, conn: Conn = Depends(get_conn)):
    return chat.iniciar(conn, slug, body.telefone, body.nome)


@router.post("/web/{slug}/messages", summary="Chat de teste: enviar mensagem", dependencies=[Depends(_chat_teste)])
def chat_mensagem(slug: str, body: MensagemChat, conn: Conn = Depends(get_conn)):
    return chat.receber(conn, slug, body.telefone, body.texto)


# ---------------------------------------------------------------------------
# Desenvolvimento
# ---------------------------------------------------------------------------
@router.post("/dev/reset-demo", summary="Reinicia os dados de teste da clínica de apresentação, sem apagar a clínica (D56, D61; só com ENV=dev)")
def reset_demo(request: Request, conn: Conn = Depends(get_conn)):
    exigir_super_admin(request)
    if get_settings().env != "dev":
        raise AgendaError("SO_HUMANO", "Disponível só em desenvolvimento.")
    from app.demo import criar_demo

    clinic_id = criar_demo(conn, reset=True)
    return {"clinic_id": clinic_id}


def _so_dev() -> None:
    if get_settings().env != "dev":
        raise AgendaError("SO_HUMANO", "Disponível só em desenvolvimento.")


def _estado_relogio(conn, clinic_id: UUID | None) -> dict:
    agora = relogio.agora()
    prox = None
    if clinic_id:
        r = conn.execute(
            """select min(scheduled_for) from outbound_messages
               where clinic_id = %s and status = 'agendada' and kind = 'lembrete' and scheduled_for > %s""",
            (clinic_id, agora),
        ).fetchone()
        prox = r[0] if r else None
    return {
        "agora": agora,
        "simulado": relogio.deslocamento() > timedelta(0),
        "adiantado_min": round(relogio.deslocamento().total_seconds() / 60),
        "proximo_lembrete": prox,
        "envio_automatico": agendador._thread is not None,
    }


@router.get("/dev/relogio", summary="Relógio de teste: horário simulado e próximo lembrete (só com ENV=dev)")
def ver_relogio(clinic_id: UUID | None = None, conn: Conn = Depends(get_conn)):
    _so_dev()
    return _estado_relogio(conn, clinic_id)


@router.post("/dev/relogio/proximo-lembrete", summary="Adianta o relógio até o próximo lembrete e envia a fila")
def relogio_proximo_lembrete(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    _so_dev()
    prox = _estado_relogio(conn, clinic_id)["proximo_lembrete"]
    if not prox:
        raise AgendaError("DADOS_INVALIDOS", "Não há lembrete na fila desta clínica.")
    relogio.avancar_para(prox + timedelta(seconds=1))
    conn.commit()
    return {"rodada": rodada(), **_estado_relogio(conn, clinic_id)}


@router.post("/dev/relogio/zerar", summary="Volta o relógio para o horário real")
def relogio_zerar(clinic_id: UUID | None = None, conn: Conn = Depends(get_conn)):
    _so_dev()
    relogio.zerar()
    return _estado_relogio(conn, clinic_id)


@router.post("/dev/mensagens/rodar", summary="Envia agora a fila vencida (sem esperar os 30 s)")
def mensagens_rodar():
    _so_dev()
    return rodada()


# ---------------------------------------------------------------------------
# Configurações › Mensagens: aniversário (RN-DP-01/02)
# ---------------------------------------------------------------------------
class ConfigAniversario(BaseModel):
    ativo: bool
    texto: str = Field(min_length=1, max_length=lembretes.LIMITE_TEXTO_ANIVERSARIO)
    hora: str = Field("09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class PreviaAniversario(BaseModel):
    texto: str = Field(min_length=1, max_length=lembretes.LIMITE_TEXTO_ANIVERSARIO)


def _exemplo_nome(conn, clinic_id: UUID) -> str:
    r = conn.execute(
        "select name from patients where clinic_id = %s and name is not null order by birth_date is null, created_at limit 1",
        (clinic_id,),
    ).fetchone()
    return r[0] if r else "Maria Souza"


@router.get("/clinics/{clinic_id}/mensagens/aniversario", summary="Configuração da mensagem de aniversário")
def ver_aniversario(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    c = servico.carregar_clinica(conn, clinic_id)
    cfg = c["settings"] or {}
    texto = lembretes.texto_aniversario(cfg)
    return {
        "ativo": bool(cfg.get("aniversario_ativo", False)),
        "texto": texto,
        "hora": c["regras"].aniversario_hora,
        "previa": lembretes.montar_aniversario(texto, _exemplo_nome(conn, clinic_id), c["name"]),
        "limite": lembretes.LIMITE_TEXTO_ANIVERSARIO,
    }


class ConfigAutomacoes(BaseModel):
    """Etapa 25 (RN-AU): pós-consulta e retorno. Textos com {nome}, {clinica} e (pós-consulta) {procedimento}."""
    pos_consulta_ativo: bool
    pos_consulta_hora: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    pos_consulta_texto: str = Field(min_length=1, max_length=1000)
    pos_consulta_excluir: list[UUID] = Field(default_factory=list, max_length=100)
    retorno_ativo: bool
    retorno_hora: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    retorno_meses: int = Field(ge=1, le=36)
    retorno_texto: str = Field(min_length=1, max_length=1000)
    retorno_texto2: str = Field(min_length=1, max_length=1000)


@router.get("/clinics/{clinic_id}/mensagens/automacoes", summary="Pós-consulta e retorno automáticos")
def ver_automacoes(clinic_id: UUID, conn: Conn = Depends(get_conn)):
    from app.mensagens import automacoes

    c = servico.carregar_clinica(conn, clinic_id)
    cfg = automacoes.config(c["settings"])
    nome = _exemplo_nome(conn, clinic_id)
    return {**cfg, "previa": {
        "pos_consulta": automacoes.montar(cfg["pos_consulta_texto"], nome, c["name"], "Limpeza"),
        "retorno": automacoes.montar(cfg["retorno_texto"], nome, c["name"]),
        "retorno2": automacoes.montar(cfg["retorno_texto2"], nome, c["name"]),
    }}


@router.put("/clinics/{clinic_id}/mensagens/automacoes", summary="Salvar pós-consulta e retorno (só o administrador)")
def salvar_automacoes(clinic_id: UUID, body: ConfigAutomacoes, request: Request, conn: Conn = Depends(get_conn)):
    exigir_admin_clinica(request, clinic_id)
    servico.carregar_clinica(conn, clinic_id)
    dados = body.model_dump()
    dados["pos_consulta_excluir"] = [str(x) for x in body.pos_consulta_excluir]
    for k in ("pos_consulta_texto", "retorno_texto", "retorno_texto2"):
        dados[k] = dados[k].strip()
    conn.execute("update clinics set settings = coalesce(settings, '{}'::jsonb) || %s where id = %s", (Jsonb(dados), clinic_id))
    return ver_automacoes(clinic_id, conn)


@router.post("/clinics/{clinic_id}/mensagens/aniversario/previa", summary="Prévia com dados reais (sem salvar)")
def previa_aniversario(clinic_id: UUID, body: PreviaAniversario, conn: Conn = Depends(get_conn)):
    c = servico.carregar_clinica(conn, clinic_id)
    return {"previa": lembretes.montar_aniversario(body.texto, _exemplo_nome(conn, clinic_id), c["name"])}


@router.put("/clinics/{clinic_id}/mensagens/aniversario", summary="Salvar a mensagem de aniversário")
def salvar_aniversario(clinic_id: UUID, body: ConfigAniversario, request: Request, conn: Conn = Depends(get_conn)):
    exigir_admin_clinica(request, clinic_id)
    servico.carregar_clinica(conn, clinic_id)
    conn.execute(
        "update clinics set settings = coalesce(settings, '{}'::jsonb) || %s where id = %s",
        (Jsonb({"aniversario_ativo": body.ativo, "aniversario_texto": body.texto.strip(), "aniversario_hora": body.hora}),
         clinic_id),
    )
    return ver_aniversario(clinic_id, conn)
