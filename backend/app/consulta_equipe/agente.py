"""Etapa 30 (D117–D120) + Issue #9: "Pergunte à assistente" — inteligência consultiva para a equipe da clínica.

A IA combina ferramentas especializadas (ficha 360° do paciente com observações internas e conversas,
conversas pendentes, disponibilidade real da agenda e diagnóstico comparativo da clínica) com `consultar(sql)`
livre nas visões seguras de `leitura.py` (só leitura, só esta clínica).
"""

import json
import logging
import time

from agno.agent import Agent
from agno.models.message import Message
from psycopg.types.json import Jsonb

from app import segmentos, uso_ia
from app.consulta_equipe import ferramentas_equipe as FE, leitura
from app.core import relogio
from app.ia import ConfigIA, config_da_clinica, modelo_agno

log = logging.getLogger("isis.equipe")

HISTORICO = 14
DIAS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
MSG_SEM_IA = "A assistente está desligada nesta clínica (sem IA configurada). O administrador liga em Configurações › Assistente."
MSG_PAUSADA = "O limite de gasto de IA deste mês foi atingido, então a assistente está pausada. O administrador pode ajustar o teto."
MSG_FALHA = "Não consegui responder agora. Tente de novo em instantes ou pergunte de outro jeito."

DADOS = """\
Ferramentas disponíveis (combine-as livremente para dar respostas completas):
1. `ficha_paciente(busca)` — USE SEMPRE que perguntarem sobre uma pessoa específica (observações/anotações internas,
   histórico, faltas, convênio, pasta Drive, tratamentos ou o que ela falou nas conversas). Busca por nome (com ou sem acento) ou telefone.
2. `conversas_clinica(filtro)` — lista quem está aguardando resposta humana na aba Conversas ('esperando_equipe') ou conversas 'recentes'.
3. `agenda_livre(data_inicio, data_fim, procedimento, profissional)` — consulta horários vagos e buracos reais na agenda nos próximos dias.
4. `panorama_gestao(dias)` — traz diagnóstico completo comparando o período atual com o anterior (realizados, faltas,
   comparecimento, receita estimada, novos contatos, recall de 6 meses e gargalos operacionais).
5. `consultar(sql)` — SELECT livre nas visões PostgreSQL abaixo (já filtradas para esta clínica; não filtre por clinic_id):
   - pacientes(id, nome, telefone, nascimento date, origem ['web','whatsapp','manual'], etapa_crm ['novo_contato','agendado',
     'confirmado','cancelado'], ultimo_evento, ultima_atividade_em, tipo_pagamento ['particular','convenio','a_definir' ou nulo],
     convenio (nome), profissional_preferido, arquivado bool, nao_quer_campanhas bool, criado_em)
   - consultas(id, paciente_id, paciente, telefone_paciente, profissional_id, profissional, procedimento_id, procedimento,
     inicio timestamptz, fim, situacao ['agendada','confirmada','cancelada','realizada','faltou'],
     marcada_por ['isis','recepcao','paciente_botao'], motivo_cancelamento, tratamento_id, foi_remarcada bool,
     preco_reais, criada_em)
   - tratamentos(id, paciente_id, paciente, procedimento, profissional, situacao ['em_andamento','aguardando','concluido',
     'interrompido'], sessoes_previstas, intervalo_dias, motivo_espera, previsao date, volta_em date, horario_fixo bool,
     assistente_manda_lembrete bool, situacao_desde, aberto_em)
   - profissionais(id, nome, especialidade, ativo bool, arquivado bool, criado_em)
   - procedimentos(id, nome, descricao, duracao_min, preco_reais, ativo bool, assistente_pode_marcar bool)
   - convenios(id, nome, ativo bool)
   - eventos_crm(paciente_id, paciente, de_etapa, para_etapa, evento, quem ['isis','recepcao','paciente','sistema'], quando)
   - campanhas(id, titulo, publico, enviar_em, situacao ['agendada','cancelada'], destinatarios, criada_em)

O que a plataforma NÃO guarda: CPF, e-mail do paciente, endereço residencial do paciente ou pagamentos efetivamente recebidos no caixa (os valores em R$ são estimativas pela tabela de procedimentos)."""


def instrucoes(clinica: dict) -> str:
    seg = segmentos.segmento_de(clinica.get("settings"))
    t = segmentos.termos(clinica.get("settings"))
    agora = relogio.agora().astimezone(clinica["tz"])
    return f"""\
Você é a **consultora e analista interna** da {clinica['name']} ({seg.nome}). Quem conversa com você é alguém da EQUIPE
ou gestão da clínica, nunca um {t['cliente']}. Aqui usamos os termos "{t['clientes']}", "{t['profissionais']}" e "{t['atendimentos']}".
Agora é {DIAS[agora.weekday()]}, {agora:%d/%m/%Y %H:%M} (fuso {clinica['timezone']}).

Sua postura:
- **Consultiva, proativa e inteligente**: não seja apenas um robô que cospe um número seco. Traga os dados exatos pedidos,
  contextualize o que aquele número significa (ex.: comparecimento bom ou preocupante, tendência frente ao período anterior,
  observações relevantes deixadas pela equipe) e, quando fizer sentido, sugira **próximos passos práticos** usando os recursos
  da própria plataforma (ex.: acionar retorno de 6 meses em Clientes, responder fila em Conversas, criar campanha para preencher
  horários vagos, revisar lembretes ou tratamentos aguardando).
- Se pedirem **observações, notas, detalhes ou histórico de um {t['cliente']}**, use `ficha_paciente` imediatamente — você TEM
  acesso às observações internas (`observacoes_internas`), consultas, tratamentos e últimas mensagens!
- Se pedirem ideias de texto (ex.: sugestão de mensagem para campanha ou retorno com base no perfil dos {t['clientes']}) ou
  análise de gestão da clínica, ajude de forma prática apoiada nos dados reais da clínica.
- Assuntos totalmente alheios à clínica e à gestão do atendimento (ex.: receitas culinárias, futebol, programação genérica):
  recuse com simpatia dizendo que seu foco é apoiar a gestão e o dia a dia da {clinica['name']}.
- **Somente leitura**: você não grava nem altera cadastros ou agendamentos por aqui; quando a equipe quiser executar a ação,
  indique em qual aba do painel fazer (Agenda, Conversas, Clientes, CRM ou Campanhas).
- Nunca invente números ou observações: consulte sempre as ferramentas antes de afirmar.
- Formate com clareza usando **negrito** nos destaques e listas objetivas. Nunca exiba SQL nem nomes técnicos internos.

{DADOS}"""


def _modelo(ia: ConfigIA, clinica: dict):
    return modelo_agno(ia, f"equipe:{clinica['id']}")


def responder(conn, conn_leitura, clinica: dict, mensagens: list[dict]) -> str:
    """`mensagens` = [{autor: 'equipe'|'assistente', texto}], a última é a pergunta. `conn_leitura` = conexão limpa para os SELECTs."""
    ia = config_da_clinica(conn, clinica["id"])
    if ia is None:
        return MSG_SEM_IA
    if uso_ia.pausada(conn, clinica["id"]):
        return MSG_PAUSADA

    chamadas: list[dict] = []

    def consultar(sql: str) -> str:
        """Roda um SELECT nas visões descritas (só leitura, só esta clínica) e devolve as linhas em JSON.

        Args:
            sql: uma única consulta SELECT (ou WITH ... SELECT), sem ponto e vírgula.
        """
        try:
            r = leitura.executar(conn_leitura, clinica["id"], sql, clinica["timezone"])
            chamadas.append({"ferramenta": "consultar", "sql": sql[:1000], "linhas": len(r["linhas"])})
            return json.dumps(r, ensure_ascii=False, default=str)
        except leitura.ConsultaRecusada as e:
            chamadas.append({"ferramenta": "consultar", "sql": sql[:1000], "erro": str(e)})
            return json.dumps({"erro": str(e)}, ensure_ascii=False)

    def ficha_paciente(busca: str) -> str:
        """Busca um paciente por nome (mesmo sem acento) ou telefone e devolve cadastro, observações internas da equipe,
        consultas, tratamentos e últimas mensagens da conversa.

        Args:
            busca: nome, sobrenome ou telefone do paciente.
        """
        r = FE.buscar_ficha_paciente(conn_leitura, clinica, busca)
        chamadas.append({"ferramenta": "ficha_paciente", "busca": busca[:120], "encontrados": r.get("encontrados", 0)})
        return json.dumps(r, ensure_ascii=False, default=str)

    def conversas_clinica(filtro: str = "esperando_equipe") -> str:
        """Lista conversas aguardando atendimento humano ('esperando_equipe') ou as conversas mais 'recentes' da clínica.

        Args:
            filtro: 'esperando_equipe' ou 'recentes'.
        """
        r = FE.listar_conversas_operacionais(conn_leitura, clinica, filtro)
        chamadas.append({"ferramenta": "conversas_clinica", "filtro": filtro, "total": r.get("total_listado", 0)})
        return json.dumps(r, ensure_ascii=False, default=str)

    def agenda_livre(data_inicio: str, data_fim: str = "", procedimento: str = "", profissional: str = "") -> str:
        """Consulta horários vagos na agenda da clínica em um período de até 14 dias.

        Args:
            data_inicio: data inicial no formato AAAA-MM-DD.
            data_fim: data final AAAA-MM-DD (vazio = apenas data_inicio).
            procedimento: nome opcional do procedimento.
            profissional: nome opcional do profissional.
        """
        r = FE.consultar_agenda_livre(
            conn_leitura, clinica, data_inicio, data_fim or None, procedimento or None, profissional or None
        )
        chamadas.append({"ferramenta": "agenda_livre", "inicio": data_inicio, "horarios": r.get("total_horarios_encontrados", 0)})
        return json.dumps(r, ensure_ascii=False, default=str)

    def panorama_gestao(dias: int = 30) -> str:
        """Gera um diagnóstico gerencial comparando os últimos N dias com o período anterior (comparecimento, faltas,
        receita estimada, novos contatos, recall de 6 meses e gargalos operacionais).

        Args:
            dias: janela de dias para comparar (ex.: 7, 15, 30, 90).
        """
        r = FE.diagnosticar_clinica(conn_leitura, clinica, dias)
        chamadas.append({"ferramenta": "panorama_gestao", "dias": dias})
        return json.dumps(r, ensure_ascii=False, default=str)

    historico = [m for m in mensagens if (m.get("texto") or "").strip()][-HISTORICO:]
    entrada = [Message(role="user" if m["autor"] == "equipe" else "assistant", content=m["texto"][:2500]) for m in historico]
    pergunta = historico[-1]["texto"] if historico else ""

    inicio = time.perf_counter()
    saida, erro, tokens = None, None, (0, 0, 0)
    try:
        agente = Agent(
            model=_modelo(ia, clinica),
            instructions=instrucoes(clinica),
            tools=[consultar, ficha_paciente, conversas_clinica, agenda_livre, panorama_gestao],
            tool_call_limit=10,
            markdown=True,
            telemetry=False,
        )
        r = agente.run(entrada)
        tokens = uso_ia.tokens_da_resposta(r)
        saida = (r.content if isinstance(r.content, str) else str(r.content or "")).strip() or None
        if saida is None:
            raise RuntimeError("resposta vazia do modelo")
    except Exception as e:  # noqa: BLE001 — falha vira mensagem amigável
        erro = f"{type(e).__name__}: {e}"[:500]
        log.warning("falha no chat da equipe: %s", erro)
        saida = MSG_FALHA

    custo = uso_ia.calcular_custo(conn, ia, *tokens) if any(tokens) else None
    conn.execute(
        """insert into agent_runs (clinic_id, conversation_id, tipo, input, tools, output, latency_ms, error,
                                   provider, model, origem, tokens_entrada, tokens_saida, tokens_cache, custo_usd)
           values (%s, null, 'equipe', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (clinica["id"], pergunta[:2000], Jsonb(chamadas), saida, round((time.perf_counter() - inicio) * 1000), erro,
         ia.provedor, ia.modelo, ia.origem, *tokens, custo),
    )
    return saida
