"""Issue #5: Resumo automático no handoff e copiloto ("Sugerir resposta") para a recepção."""

from datetime import datetime
import json
import re
import time
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import ia, segmentos, uso_ia
from app.agenda.erros import AgendaError
from app.painel.avisos import quando

FERRAMENTAS_RESUMO = ("chamar_humano", "copiloto_handoff")


def extrair_handoff(runs: list[tuple]) -> dict | None:
    """Extrai {motivo, resumo, quando} da execução mais recente que transferiu ou resumiu a conversa."""
    for tools, criado_em in runs:
        if not isinstance(tools, list):
            continue
        for chamada in reversed(tools):
            if not isinstance(chamada, dict) or chamada.get("ferramenta") not in FERRAMENTAS_RESUMO:
                continue
            args = chamada.get("args") or chamada.get("argumentos") or {}
            motivo = (args.get("motivo") or "").strip()
            resumo = (args.get("resumo") or "").strip()
            if motivo or resumo:
                return {"motivo": motivo or None, "resumo": resumo or None, "quando": criado_em}
    return None


def buscar_handoff(conn, clinic_id: UUID, conversa_id: UUID) -> dict | None:
    rows = conn.execute(
        """select tools, created_at from agent_runs
           where clinic_id = %s and conversation_id = %s and tools <> '[]'::jsonb
           order by created_at desc limit 8""",
        (clinic_id, conversa_id),
    ).fetchall()
    return extrair_handoff(rows)


def parsear_json_copiloto(texto: str) -> tuple[str, str]:
    """Lê {"resumo": ..., "sugestao": ...} mesmo se o modelo envolver em ```json."""
    limpo = (texto or "").strip()
    m = re.search(r"\{.*\}", limpo, flags=re.DOTALL)
    if m:
        try:
            d = json.loads(m.group(0))
            if isinstance(d, dict):
                return str(d.get("resumo") or "").strip()[:500], str(d.get("sugestao") or "").strip()[:2000]
        except ValueError:
            pass
    return "", limpo[:2000]


def _tokens_openai(resp, estilo: str) -> tuple[int, int, int]:
    uso = getattr(resp, "usage", None)
    if not uso:
        return 0, 0, 0
    if estilo == "responses":
        ent = int(getattr(uso, "input_tokens", 0) or 0)
        sai = int(getattr(uso, "output_tokens", 0) or 0)
        det = getattr(uso, "input_tokens_details", None)
        cache = int(getattr(det, "cached_tokens", 0) or 0) if det else 0
        return ent, sai, cache
    ent = int(getattr(uso, "prompt_tokens", 0) or 0)
    sai = int(getattr(uso, "completion_tokens", 0) or 0)
    det = getattr(uso, "prompt_tokens_details", None)
    cache = int(getattr(det, "cached_tokens", 0) or 0) if det else 0
    return ent, sai, cache


def sugerir_para_equipe(conn, clinica: dict, conversa_id: UUID) -> dict:
    """Gera (ou atualiza) o resumo do caso e sugere uma resposta pronta para a recepcionista revisar."""
    cfg_ia = ia.config_da_clinica(conn, clinica["id"])
    if cfg_ia is None:
        raise AgendaError("IA_DESLIGADA", "A assistente está desligada (a clínica não tem chave de IA configurada).")
    if uso_ia.pausada(conn, clinica["id"]):
        raise AgendaError("IA_DESLIGADA", "O teto mensal de IA foi atingido. Ajuste em Configurações › Uso da IA.")

    cur = conn.cursor(row_factory=dict_row)
    dados = cur.execute(
        """select cv.id, cv.patient_id, p.name, p.phone, p.convenio, ci.name as nome_convenio,
                  (select json_agg(row_to_json(m)) from (
                     select author, direction, content, created_at from messages
                     where conversation_id = cv.id and clinic_id = cv.clinic_id and author <> 'sistema'
                     order by created_at desc limit 20
                   ) m) as msgs,
                  (select row_to_json(prx) from (
                     select a.starts_at, a.status, s.name as procedimento, pr.name as profissional
                     from appointments a join services s on s.id = a.service_id join professionals pr on pr.id = a.professional_id
                     where a.clinic_id = cv.clinic_id and a.patient_id = cv.patient_id
                       and a.status in ('agendada', 'confirmada') and a.starts_at > now()
                     order by a.starts_at limit 1
                   ) prx) as proxima
           from conversations cv
           join patients p on p.id = cv.patient_id and p.clinic_id = cv.clinic_id
           left join clinic_insurances ci on ci.id = p.insurance_id and ci.clinic_id = p.clinic_id
           where cv.clinic_id = %s and cv.id = %s""",
        (clinica["id"], conversa_id),
    ).fetchone()
    if not dados:
        raise AgendaError("DADOS_INVALIDOS", "Conversa não encontrada.")

    msgs = list(reversed(dados["msgs"] or []))
    if not msgs:
        raise AgendaError("DADOS_INVALIDOS", "Ainda não há mensagens nesta conversa para sugerir resposta.")

    t = segmentos.termos(clinica["settings"])
    tratamento = (clinica["settings"] or {}).get("tratamento", "você")
    tz = clinica["tz"]
    prox = dados["proxima"]
    if prox and prox.get("starts_at"):
        dt_prox = prox["starts_at"] if isinstance(prox["starts_at"], datetime) else datetime.fromisoformat(prox["starts_at"])
        ctx_prox = f"{prox['procedimento']} com {prox['profissional']} em {quando(dt_prox, tz)} ({prox['status']})"
    else:
        ctx_prox = "nenhum"
    conv_txt = dados["nome_convenio"] or dados["convenio"] or "não informado"

    transcricao_chat = "\n".join(
        f"[{'Contato' if m['direction'] == 'in' else ('Equipe' if m['author'] == 'recepcao' else 'Assistente')}]: {m['content']}"
        for m in msgs
    )
    sistema = (
        f"Você é o copiloto da recepção de {clinica['name']}. "
        f"Analise a conversa abaixo e devolva APENAS um JSON válido com duas chaves:\n"
        f'- "resumo": 1 ou 2 frases curtas e diretas explicando para a recepcionista quem é a pessoa e o que ela precisa agora.\n'
        f'- "sugestao": rascunho de resposta cordial, natural e curto em português do Brasil para a recepcionista enviar pelo WhatsApp '
        f"(texto simples, sem markdown, trate por '{tratamento}', quem é atendido = '{t['cliente']}', horário = '{t['atendimento']}'). "
        f"Nunca invente preços, diagnósticos ou horários específicos que não estejam na conversa; se precisar oferecer horário ou valor, "
        f"deixe claro o espaço ou pergunte a preferência."
    )
    usuario_prompt = (
        f"Contato: {dados['name'] or 'Sem nome'} ({dados['phone']}) · Convênio: {conv_txt}\n"
        f"Próximo agendamento: {ctx_prox}\n\n"
        f"Últimas mensagens:\n{transcricao_chat}"
    )

    anterior = buscar_handoff(conn, clinica["id"], conversa_id)
    motivo = (anterior or {}).get("motivo") or "atendimento manual"
    inicio = time.perf_counter()
    try:
        cli = ia.cliente(cfg_ia, sessao=f"copiloto:{conversa_id}", timeout=35)
        if cfg_ia.estilo == "responses":
            resp = cli.responses.create(
                model=cfg_ia.modelo,
                instructions=sistema,
                input=usuario_prompt,
                store=False,
            )
            bruto = resp.output_text or ""
        else:
            resp = cli.chat.completions.create(
                model=cfg_ia.modelo,
                messages=[{"role": "system", "content": sistema}, {"role": "user", "content": usuario_prompt}],
            )
            bruto = (resp.choices[0].message.content or "") if resp.choices else ""
        tokens = _tokens_openai(resp, cfg_ia.estilo)
    except Exception as e:  # noqa: BLE001
        raise AgendaError("ENVIO_FALHOU", ia.explicar_erro(e)) from e

    resumo, sugestao = parsear_json_copiloto(bruto)
    if not sugestao:
        raise AgendaError("ENVIO_FALHOU", "A IA não conseguiu montar uma sugestão agora. Tente novamente.")

    custo = uso_ia.calcular_custo(conn, cfg_ia, *tokens) if any(tokens) else None
    ferramentas_log = [{"ferramenta": "copiloto_handoff", "args": {"motivo": motivo, "resumo": resumo}}] if resumo else []
    conn.execute(
        """insert into agent_runs (clinic_id, conversation_id, tipo, input, tools, output, latency_ms,
                                   provider, model, origem, tokens_entrada, tokens_saida, tokens_cache, custo_usd)
           values (%s, %s, 'equipe', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (clinica["id"], conversa_id, "[copiloto recepção]", Jsonb(ferramentas_log), sugestao,
         round((time.perf_counter() - inicio) * 1000), cfg_ia.provedor, cfg_ia.modelo, cfg_ia.origem, *tokens, custo),
    )
    return {"motivo": motivo, "resumo": resumo or (anterior or {}).get("resumo"), "sugestao": sugestao}
