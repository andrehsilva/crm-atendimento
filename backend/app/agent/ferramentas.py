"""Ferramentas da Ísis.

Regra de ouro (CLAUDE.md): a identidade vem da SESSÃO. Clínica e telefone do paciente ficam
"presos" dentro das ferramentas quando elas são criadas; o modelo nunca escolhe de quem é a consulta.
Toda mudança na agenda passa pelo mesmo motor da recepção (app.agenda.servico).
"""

import json
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import convenios, tratamentos
from app.agenda import servico
from app.agenda.erros import AgendaError
from app.agent.contexto import dados_clinica
from app.eventos import avisar
from app.painel import crm
from app.painel.avisos import quando

MAX_SLOTS = 8


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn").strip()


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _erro(e: AgendaError) -> str:
    return _json({"ok": False, "erro": e.codigo, "mensagem": e.mensagem})


class _Desfazer(Exception):
    """Usada para validar uma ação "de mentira" (roda tudo e desfaz)."""


@dataclass
class Sessao:
    conn: psycopg.Connection
    clinica: dict
    paciente: dict
    conversa: dict
    agora: datetime
    chamadas: list = field(default_factory=list)  # log para agent_runs

    @property
    def cid(self) -> UUID:
        return self.clinica["id"]

    @property
    def tz(self):
        return self.clinica["tz"]


def criar_ferramentas(s: Sessao) -> list:
    conn = s.conn

    def log(nome: str, args: dict, resultado: str) -> str:
        s.chamadas.append({"ferramenta": nome, "args": args, "resultado": resultado[:1500]})
        return resultado

    # ---------------------------------------------------------------- resolução de nomes
    def _procedimento(nome: str) -> dict:
        servs = conn.cursor(row_factory=dict_row).execute(
            "select id, name, bookable_by_ai from services where clinic_id = %s and active", (s.cid,)
        ).fetchall()
        alvo = _sem_acento(nome)
        achados = [x for x in servs if alvo == _sem_acento(x["name"])] or [
            x for x in servs if alvo in _sem_acento(x["name"]) or _sem_acento(x["name"]).split(" (")[0] in alvo
        ]
        if len(achados) != 1:
            raise AgendaError("DADOS_INVALIDOS", "Procedimento não identificado. Opções: " + ", ".join(x["name"] for x in servs))
        return achados[0]

    def _profissional(nome: str | None) -> dict | None:
        if not nome or _sem_acento(nome) in ("", "tanto faz", "qualquer", "qualquer um", "sem preferencia"):
            return None
        profs = conn.cursor(row_factory=dict_row).execute(
            "select id, name from professionals where clinic_id = %s and active", (s.cid,)
        ).fetchall()
        alvo = _sem_acento(nome).replace("dra.", "").replace("dr.", "").strip()
        achados = [p for p in profs if alvo and alvo in _sem_acento(p["name"])]
        if len(achados) != 1:
            raise AgendaError("DADOS_INVALIDOS", "Profissional não identificado. Opções: " + ", ".join(p["name"] for p in profs))
        return achados[0]

    def _data(texto: str) -> date:
        try:
            return date.fromisoformat(texto[:10])
        except ValueError as e:
            raise AgendaError("DADOS_INVALIDOS", "Use a data no formato AAAA-MM-DD.") from e

    def _instante(texto: str) -> datetime:
        try:
            dt = datetime.fromisoformat(texto)
        except ValueError as e:
            raise AgendaError("DADOS_INVALIDOS", "Use data e hora no formato AAAA-MM-DDTHH:MM.") from e
        return dt if dt.tzinfo else dt.replace(tzinfo=s.tz)

    def _consulta_minha(consulta_id: str) -> dict:
        try:
            uid = UUID(consulta_id)
        except ValueError as e:
            raise AgendaError("CONSULTA_NAO_ENCONTRADA", "Consulta não encontrada.") from e
        minhas = servico.consultas_do_paciente(conn, s.cid, s.paciente["phone"], agora=s.agora)
        for c in minhas:
            if c["id"] == uid:
                return c
        raise AgendaError("NAO_E_SUA", "Essa consulta não está entre as consultas futuras deste telefone.")

    def _validar(fn) -> dict:
        """Roda a ação dentro de um savepoint e DESFAZ — valida todas as regras sem gravar."""
        res: dict = {}
        try:
            with conn.transaction():
                res = fn()
                raise _Desfazer
        except _Desfazer:
            pass
        return res

    def _token(acao: str, payload: dict, resumo: str) -> str:
        tid = conn.execute(
            """insert into action_tokens (clinic_id, patient_id, action, payload, resumo)
               values (%s, %s, %s, %s, %s) returning id""",
            (s.cid, s.paciente["id"], acao, Jsonb(payload), resumo),
        ).fetchone()[0]
        return str(tid)

    # ---------------------------------------------------------------- ferramentas
    def info_clinica() -> str:
        """Dados da clínica: endereço, telefone, horário de funcionamento, profissionais e procedimentos (com duração e, se a clínica permitir, preço)."""
        return log("info_clinica", {}, _json(dados_clinica(conn, s.clinica)))

    def horarios_livres(procedimento: str, data_inicio: str, data_fim: str | None = None,
                        profissional: str | None = None, turno: str | None = None) -> str:
        """Busca horários livres de verdade na agenda.

        Args:
            procedimento: nome do procedimento (ex.: "Limpeza").
            data_inicio: primeiro dia a buscar, formato AAAA-MM-DD.
            data_fim: último dia a buscar (AAAA-MM-DD). Se vazio, busca só data_inicio.
            profissional: nome de quem atende, ou vazio/"tanto faz" para qualquer um.
            turno: "manha", "tarde" ou vazio para o dia todo.
        """
        args = {"procedimento": procedimento, "data_inicio": data_inicio, "data_fim": data_fim, "profissional": profissional, "turno": turno}
        try:
            serv = _procedimento(procedimento)
            prof = _profissional(profissional)
            _faltas_ok()  # RN-AG-16: faltas repetidas → a recepção marca
            _tratamento_liberado(serv)  # RN-TR-04: aguardando → nem busca horário
            ini = _data(data_inicio)
            fim = _data(data_fim) if data_fim else ini
            if (fim - ini).days > 14:
                fim = ini + timedelta(days=14)
            slots = servico.horarios_livres(conn, s.cid, serv["id"], ini, fim, prof and prof["id"],
                                            s.paciente["phone"], agora=s.agora, limite=300)
            t = _sem_acento(turno or "")
            if t.startswith("manh"):
                slots = [x for x in slots if x["starts_at"].hour < 12]
            elif t.startswith("tard"):
                slots = [x for x in slots if x["starts_at"].hour >= 12]
            saida = [
                {"inicio": x["starts_at"].strftime("%Y-%m-%dT%H:%M"), "quando": quando(x["starts_at"], s.tz),
                 "profissional": x["profissional"], **({"profissional_de_referencia": True} if x["preferido"] else {})}
                for x in slots[:MAX_SLOTS]
            ]
            r = {"ok": True, "procedimento": serv["name"], "horarios": saida,
                 "observacao": "ofereça no máximo 3" if saida else "sem horários livres nesse período; sugira outros dias"}
            if not serv["bookable_by_ai"]:
                r["aviso"] = "este procedimento é marcado só pela recepção: use chamar_humano"
            # RN-AG-08 (achado da Etapa 8): avisa o limite ANTES de oferecer horários para uma consulta NOVA.
            # RN-TR-08: sessão de tratamento aberto não conta (nem a que vai ser marcada, nem as já marcadas)
            limite = s.clinica["regras"].limite_consultas_futuras
            futuras = tratamentos.futuras_que_contam(conn, s.cid, s.paciente["id"], s.agora)
            sessao_de_tratamento = tratamentos.aberto(conn, s.cid, s.paciente["id"], serv["id"]) is not None
            ja_marcadas = ([] if s.conversa.get("_widget_publico")
                           else servico.consultas_do_paciente(conn, s.cid, s.paciente["phone"], agora=s.agora))
            if sessao_de_tratamento:
                r["tratamento"] = "é a próxima sessão do tratamento em andamento: não conta no limite de consultas"
            elif futuras >= limite:
                r["limite_de_consultas"] = (
                    f"o paciente já tem {futuras} consulta(s) futura(s) e o limite da clínica é {limite}: "
                    "uma consulta NOVA não pode ser marcada. Se ele quer marcar mais uma, explique o limite e ofereça "
                    "remarcar ou cancelar uma das que já tem. (Se ele está remarcando, pode seguir.)")
            elif ja_marcadas:
                r["ja_tem_agendado"] = [
                    f"{c['procedimento']} com {c['profissional']} em {quando(c['starts_at'], s.tz)}" for c in ja_marcadas
                ]
                r["aviso_ja_agendado"] = (
                    "se você ainda não avisou nesta conversa, lembre a pessoa desse(s) horário(s) já marcado(s) "
                    "e pergunte se ela quer remarcar esse horário ou marcar um novo além dele"
                )
            return log("horarios_livres", args, _json(r))
        except AgendaError as e:
            return log("horarios_livres", args, _erro(e))

    def minhas_consultas() -> str:
        """Lista as consultas futuras do paciente desta conversa (com o id de cada uma, para remarcar ou cancelar)."""
        cs = servico.consultas_do_paciente(conn, s.cid, s.paciente["phone"], agora=s.agora)
        r = [{"id": str(c["id"]), "quando": quando(c["starts_at"], s.tz), "procedimento": c["procedimento"],
              "profissional": c["profissional"], "status": c["status"]} for c in cs]
        return log("minhas_consultas", {}, _json({"ok": True, "consultas": r}))

    def salvar_nome(nome_completo: str) -> str:
        """Salva o nome completo do paciente (obrigatório antes de marcar a primeira consulta).

        Args:
            nome_completo: nome e sobrenome, como o paciente informou.
        """
        nome = " ".join(nome_completo.split())[:200]
        if len(nome.split()) < 2:
            return log("salvar_nome", {"nome_completo": nome_completo}, _json({"ok": False, "mensagem": "Peça nome e sobrenome."}))
        conn.execute("update patients set name = %s where id = %s", (nome, s.paciente["id"]))
        s.paciente["name"] = nome
        avisar(conn, s.cid, "crm", s.paciente["id"])
        return log("salvar_nome", {"nome_completo": nome}, _json({"ok": True}))

    def _lembrete_de(consulta_id) -> str:
        """Diz à assistente se há lembrete agendado para a consulta (e quando), para ela contar ao paciente."""
        st = conn.execute("select status from appointments where id = %s", (consulta_id,)).fetchone()
        if st and st[0] == "confirmada":  # RN-AG-19 (D129)
            return (". Já ficou CONFIRMADA (marcada com menos de "
                    f"{s.clinica['regras'].confirmar_automatico_horas:g} h): o paciente não precisa confirmar e não "
                    "haverá lembrete; a mensagem da marcação vale como comprovante (conte isso ao paciente)")
        r = conn.execute("""select scheduled_for from outbound_messages where clinic_id = %s and appointment_id = %s
                            and kind = 'lembrete' and status = 'agendada' order by scheduled_for limit 1""",
                         (s.cid, consulta_id)).fetchone()
        if r:
            return f". Lembrete automático pelo WhatsApp agendado para {quando(r[0], s.tz)} (conte isso ao paciente)"
        return ". Sem lembrete automático para esta consulta (não prometa lembrete)"

    def _faltas_ok() -> None:
        """RN-AG-16 (D91): faltas repetidas → a assistente não tenta marcar; passa para a recepção (no código)."""
        try:
            servico.conferir_faltas(conn, s.clinica, s.paciente["id"], s.agora)
        except AgendaError:
            if s.conversa.get("status") != "humano":
                chamar_humano("faltas repetidas: a recepção marca")
            raise

    def _tratamento_liberado(serv: dict) -> None:
        """RN-TR-04 (D87): tratamento aguardando → recusa e deixa o pedido registrado para o sino da equipe."""
        try:
            tratamentos.conferir_marcacao(conn, s.cid, s.paciente["id"], serv["id"], "isis")
        except AgendaError:
            tratamentos.registrar_pergunta(conn, s.cid, s.paciente["id"], serv["id"])
            avisar(conn, s.cid, "crm", s.paciente["id"])
            raise

    def preparar_agendamento(procedimento: str, inicio: str, profissional: str) -> str:
        """PASSO 1 para marcar: valida o horário SEM gravar e devolve um resumo e um token.
        Pode chamar assim que a pessoa escolher o horário (mesmo antes de ter nome ou convênio), para pedir tudo junto numa mensagem só.

        Args:
            procedimento: nome do procedimento.
            inicio: data e hora escolhidas, formato AAAA-MM-DDTHH:MM (use um "inicio" de horarios_livres).
            profissional: nome de quem atende no horário escolhido.
        """
        args = {"procedimento": procedimento, "inicio": inicio, "profissional": profissional}
        try:
            serv = _procedimento(procedimento)
            prof = _profissional(profissional)
            if prof is None:
                raise AgendaError("DADOS_INVALIDOS", "Informe o profissional do horário escolhido.")
            dt = _instante(inicio)
            _faltas_ok()
            _tratamento_liberado(serv)
            # Valida disponibilidade e regras da agenda já na escolha do horário; o nome real é exigido no confirmar_acao
            nome_validacao = s.paciente.get("name") or s.paciente.get("_nome_informado") or "Paciente"
            c = _validar(lambda: servico.marcar(
                conn, s.cid, telefone=s.paciente["phone"], nome=nome_validacao, professional_id=prof["id"],
                service_id=serv["id"], inicio=dt, ator="isis", origem=s.conversa["channel"], agora=s.agora))
            resumo = f"Marcar {c['procedimento']} com {c['profissional']} em {quando(c['starts_at'], s.tz)}"
            payload = {"service_id": str(serv["id"]), "professional_id": str(prof["id"]), "inicio": dt.isoformat()}
            falta_nome = not (s.paciente.get("name") or s.paciente.get("_nome_informado"))
            falta_conv = convenios.precisa_perguntar(conn, s.clinica, s.paciente)
            if falta_nome and falta_conv:
                passo = ("mostre o resumo e, na MESMA mensagem, peça o nome completo (nome e sobrenome), "
                         "pergunte se será particular ou convênio e se pode confirmar")
            elif falta_nome:
                passo = "mostre o resumo e, na MESMA mensagem, peça o nome completo (nome e sobrenome) e pergunte se pode confirmar"
            elif falta_conv:
                passo = "mostre o resumo e, na MESMA mensagem, pergunte se será particular ou convênio e se pode confirmar"
            else:
                passo = "mostre o resumo e pergunte se pode confirmar"
            return log("preparar_agendamento", args, _json({"ok": True, "resumo": resumo, "token": _token("marcar", payload, resumo),
                                                             "proximo_passo": passo}))
        except AgendaError as e:
            return log("preparar_agendamento", args, _erro(e))

    def _aviso_politica() -> str:
        h = s.clinica["regras"].aviso_cancelamento_horas
        h = int(h) if float(h).is_integer() else h
        return (f"Atenção: faltam menos de {h} horas para a consulta; a política da clínica pede aviso com pelo menos "
                f"{h} horas de antecedência")

    def preparar_remarcacao(consulta_id: str, novo_inicio: str, profissional: str | None = None) -> str:
        """PASSO 1 para remarcar: valida a troca SEM gravar e devolve resumo e token.

        Args:
            consulta_id: id da consulta (de minhas_consultas).
            novo_inicio: nova data e hora, formato AAAA-MM-DDTHH:MM (de horarios_livres).
            profissional: nome de quem atende no novo horário (vazio = o mesmo).
        """
        args = {"consulta_id": consulta_id, "novo_inicio": novo_inicio, "profissional": profissional}
        try:
            antiga = _consulta_minha(consulta_id)
            prof = _profissional(profissional)
            dt = _instante(novo_inicio)
            r = _validar(lambda: servico.remarcar(
                conn, s.cid, appointment_id=antiga["id"], telefone=s.paciente["phone"], ator="isis",
                novo_inicio=dt, professional_id=prof and prof["id"], agora=s.agora))
            nova = r["consulta"]
            resumo = (f"Remarcar {antiga['procedimento']} de {quando(antiga['starts_at'], s.tz)} "
                      f"para {quando(nova['starts_at'], s.tz)} com {nova['profissional']}")
            if r["aviso_politica"]:  # RN-AG-07: o aviso vai DENTRO do resumo, para o paciente ver (achado da Etapa 8)
                resumo = f"{resumo}. {_aviso_politica()}"
            payload = {"consulta_id": str(antiga["id"]), "novo_inicio": dt.isoformat(),
                       "professional_id": str(prof["id"]) if prof else None}
            out = {"ok": True, "resumo": resumo, "token": _token("remarcar", payload, resumo),
                   "proximo_passo": "mostre o resumo e pergunte se pode confirmar"}
            if r["aviso_politica"]:
                out["proximo_passo"] = "mostre o resumo COM o aviso da política e pergunte se pode confirmar"
            return log("preparar_remarcacao", args, _json(out))
        except AgendaError as e:
            return log("preparar_remarcacao", args, _erro(e))

    def preparar_cancelamento(consulta_id: str, motivo: str | None = None) -> str:
        """PASSO 1 para cancelar: valida SEM gravar e devolve resumo e token.

        Args:
            consulta_id: id da consulta (de minhas_consultas).
            motivo: motivo informado pelo paciente, se houver.
        """
        args = {"consulta_id": consulta_id, "motivo": motivo}
        try:
            c = _consulta_minha(consulta_id)
            r = _validar(lambda: servico.cancelar(conn, s.cid, appointment_id=c["id"], telefone=s.paciente["phone"],
                                                  ator="isis", motivo=motivo, agora=s.agora))
            resumo = f"Cancelar {c['procedimento']} com {c['profissional']} de {quando(c['starts_at'], s.tz)}"
            if r["aviso_politica"]:  # RN-AG-07: o aviso vai DENTRO do resumo, para o paciente ver (achado da Etapa 8)
                resumo = f"{resumo}. {_aviso_politica()}"
            out = {"ok": True, "resumo": resumo,
                   "token": _token("cancelar", {"consulta_id": str(c["id"]), "motivo": motivo}, resumo),
                   "proximo_passo": "mostre o resumo e pergunte se pode confirmar"}
            if r["aviso_politica"]:
                out["proximo_passo"] = "mostre o resumo COM o aviso da política e pergunte se pode confirmar"
            return log("preparar_cancelamento", args, _json(out))
        except AgendaError as e:
            return log("preparar_cancelamento", args, _erro(e))

    def confirmar_acao(token: str) -> str:
        """PASSO 2: executa a ação preparada. Use SOMENTE depois que o paciente respondeu que confirma.

        Args:
            token: o token devolvido pela ferramenta preparar_*.
        """
        args = {"token": token}
        try:
            try:
                tid = UUID(token)
            except ValueError as e:
                raise AgendaError("DADOS_INVALIDOS", "Token inválido.") from e
            t = conn.cursor(row_factory=dict_row).execute(
                """select *, expires_at < now() as expirado from action_tokens
                   where id = %s and clinic_id = %s and patient_id = %s for update""",
                (tid, s.cid, s.paciente["id"]),
            ).fetchone()
            if not t:
                raise AgendaError("DADOS_INVALIDOS", "Token não encontrado. Prepare a ação de novo.")
            if t["used_at"]:
                raise AgendaError("STATUS_INVALIDO", "Essa ação já foi confirmada antes.")
            if t["expirado"]:
                raise AgendaError("DADOS_INVALIDOS", "O resumo expirou. Prepare a ação de novo.")
            # RN-AG-11 no CÓDIGO: o paciente precisa ter mandado mensagem DEPOIS do resumo
            respondeu = conn.execute(
                """select exists(select 1 from messages where conversation_id = %s and author = 'paciente'
                                  and created_at > %s)""",
                (s.conversa["id"], t["created_at"]),
            ).fetchone()[0]
            if not respondeu:
                raise AgendaError("DADOS_INVALIDOS",
                                  "Ainda não houve resposta do paciente a este resumo. Mostre o resumo e pergunte se pode confirmar.")
            p = t["payload"]
            if s.conversa.get("_widget_publico") and t["action"] != "marcar":
                raise AgendaError("SO_HUMANO", "Para remarcar ou cancelar horários já agendados, fale pelo WhatsApp da clínica.")
            if t["action"] == "marcar":
                nome_efetivo = s.paciente.get("name") or s.paciente.get("_nome_informado")
                c = servico.marcar(conn, s.cid, telefone=s.paciente["phone"], nome=nome_efetivo,
                                   professional_id=UUID(p["professional_id"]), service_id=UUID(p["service_id"]),
                                   inicio=datetime.fromisoformat(p["inicio"]), ator="isis", origem=s.conversa["channel"], agora=s.agora)
                if convenios.precisa_perguntar(conn, s.clinica, s.paciente):
                    convenios.registrar(conn, s.cid, s.paciente["id"], "a_definir")
                    s.paciente["convenio"] = "a_definir"
                feito = f"Marcada: {c['procedimento']} com {c['profissional']} em {quando(c['starts_at'], s.tz)}"
                feito += _lembrete_de(c["id"])
            elif t["action"] == "remarcar":
                r = servico.remarcar(conn, s.cid, appointment_id=UUID(p["consulta_id"]), telefone=s.paciente["phone"], ator="isis",
                                     novo_inicio=datetime.fromisoformat(p["novo_inicio"]),
                                     professional_id=UUID(p["professional_id"]) if p.get("professional_id") else None, agora=s.agora)
                c = r["consulta"]
                feito = f"Remarcada para {quando(c['starts_at'], s.tz)} com {c['profissional']}"
                feito += _lembrete_de(c["id"])
            else:
                r = servico.cancelar(conn, s.cid, appointment_id=UUID(p["consulta_id"]), telefone=s.paciente["phone"],
                                     ator="isis", motivo=p.get("motivo"), agora=s.agora)
                feito = "Consulta cancelada"
            conn.execute("update action_tokens set used_at = now() where id = %s", (tid,))
            return log("confirmar_acao", args, _json({"ok": True, "feito": feito,
                                                      "observacao": "o paciente vai receber a confirmação por mensagem"}))
        except AgendaError as e:
            return log("confirmar_acao", args, _erro(e))

    def registrar_convenio(tipo: str, convenio: str | None = None) -> str:
        """Registra se a pessoa vem por convênio, particular ou se ainda vai definir (pergunte só quando o contexto pedir).
        Não peça carteirinha. Se a pessoa disser que ainda não sabe, vai decidir depois ou só quiser deixar marcado,
        registre tipo="a_definir" e siga com o agendamento sem insistir.

        Args:
            tipo: "particular", "convenio" ou "a_definir".
            convenio: o nome do convênio que a pessoa disse (ex.: "Unimed"), quando for convênio.
        """
        args = {"tipo": tipo, "convenio": convenio}
        try:
            t = _sem_acento(tipo or "").replace("-", "_").replace(" ", "_")
            if t.startswith("conv"):
                t = "convenio"
            elif t.startswith("part"):
                t = "particular"
            elif t in ("a_definir", "indefinido", "nao_sei", "ainda_nao_sei", "vou_decidir", "decidir", "depois", "nao_informado", "sem_resposta"):
                t = "a_definir"
            r = convenios.registrar(conn, s.cid, s.paciente["id"], t, convenio)
            if r["ok"]:
                s.paciente["convenio"] = "a_definir" if r["rotulo"] == "A definir" else t
                avisar(conn, s.cid, "crm", s.paciente["id"])
                return log("registrar_convenio", args, _json({"ok": True, "registrado": r["rotulo"],
                                                               "proximo_passo": "siga com o atendimento"}))
            dica = {
                "qual_convenio": ("pergunte qual é o convênio; se a pessoa ainda não souber, registre tipo 'a_definir' "
                                  "e siga com o agendamento sem travar"),
                "mais_de_um": "pergunte qual destes é o da pessoa",
                "nao_atende": ("a clínica NÃO atende esse convênio: diga com gentileza, ofereça o atendimento particular "
                               "(não confirme a marcação antes de ela aceitar) e, se a pessoa aceitar, registre tipo particular. "
                               "Com dúvida ou insistência, use chamar_humano"),
            }[r["motivo"]]
            return log("registrar_convenio", args, _json({"ok": False, "convenios_atendidos": r["aceitos"], "observacao": dica}))
        except AgendaError as e:
            return log("registrar_convenio", args, _erro(e))

    def avisar_pedido_tratamento(procedimento: str) -> str:
        """Use quando a pessoa quer marcar a próxima sessão de um tratamento que está AGUARDANDO (ex.: protético).
        Registra o pedido e avisa a equipe pelo painel. Não marca nada e não passa a conversa para a equipe.

        Args:
            procedimento: o procedimento do tratamento (ex.: "Restauração").
        """
        args = {"procedimento": procedimento}
        try:
            serv = _procedimento(procedimento)
            t = tratamentos.aberto(conn, s.cid, s.paciente["id"], serv["id"])
            if not t or t["status"] != "aguardando":
                return log("avisar_pedido_tratamento", args, _json(
                    {"ok": False, "observacao": "esse tratamento não está aguardando: pode buscar horários normalmente"}))
            tratamentos.registrar_pergunta(conn, s.cid, s.paciente["id"], serv["id"])
            avisar(conn, s.cid, "crm", s.paciente["id"])
            return log("avisar_pedido_tratamento", args, _json(
                {"ok": True, "observacao": "a equipe foi avisada; diga que a clínica entra em contato quando puder seguir"}))
        except AgendaError as e:
            return log("avisar_pedido_tratamento", args, _erro(e))

    def chamar_humano(motivo: str, resumo: str = "") -> str:
        """Passa a conversa para a equipe da clínica (a Ísis para de responder até a equipe devolver).
        Use para: pedido de falar com pessoa, reclamação, urgência, procedimento só da recepção, ou dúvida sem resposta em info_clinica.
        ATENÇÃO: se a pessoa também quer marcar, remarcar ou cancelar um procedimento que você PODE agendar e fez junto uma
        dúvida secundária sem resposta (ex.: acompanhante, estacionamento), NÃO chame esta ferramenta antes de concluir o
        agendamento — avise que a equipe responde essa dúvida, conclua o agendamento primeiro e chame chamar_humano só junto com confirmar_acao.

        Args:
            motivo: motivo curto (ex.: "urgência", "encaixe", "orçamento", "pediu atendente", "reclamação", "dúvida").
            resumo: resumo objetivo em 1 ou 2 frases para a recepcionista entender o caso rápido (o que a pessoa precisa e contexto relevante).
        """
        conn.execute("update conversations set status = 'humano' where id = %s", (s.conversa["id"],))
        s.conversa["status"] = "humano"
        crm.registrar(conn, s.cid, s.paciente["id"], "aguardando_humano", "isis")
        avisar(conn, s.cid, "conversa", s.conversa["id"])
        args = {"motivo": (motivo or "").strip()[:120], "resumo": (resumo or "").strip()[:500]}
        return log("chamar_humano", args, _json({"ok": True, "observacao": "a equipe assume a conversa e você para de responder; não prometa retorno (o aviso ao paciente é automático)"}))

    if s.conversa.get("_widget_publico"):
        return [info_clinica, horarios_livres, salvar_nome, preparar_agendamento,
                confirmar_acao, registrar_convenio, chamar_humano]

    return [info_clinica, horarios_livres, minhas_consultas, salvar_nome, preparar_agendamento,
            preparar_remarcacao, preparar_cancelamento, confirmar_acao, registrar_convenio, avisar_pedido_tratamento,
            chamar_humano]
