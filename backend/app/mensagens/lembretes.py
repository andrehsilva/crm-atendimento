"""Lembretes de consulta e aniversários: quando criar, e como entender a resposta do paciente.

- RN-MS-02/03: lembrete no dia útil anterior, às 09:00; se esse horário já passou, não cria.
- RN-MS-04: "1" confirma a consulta SEM passar pela IA. "2" e "3" seguem para a Ísis, que vê o lembrete no histórico.
- RN-DP-01/03/04: aniversário 1× por ano, 29/02 → 28/02, "PARAR"/"SAIR" desliga os disparos.
"""

from datetime import date, datetime, timedelta

from psycopg.rows import dict_row

from app.agenda.erros import AgendaError
from app.eventos import avisar
from app.mensagens import regras as R
from app.painel.avisos import (
    bloco_primeira_visita,
    eh_primeira_visita,
    palavras,
    primeiro_nome,
    quando,
    sem_avisos,
)

MODELO_LEMBRETE = (
    "Olá, {nome}! Passando para lembrar {da_sua} {atendimento} na {clinica} 😊\n\n"
    "📅 {quando}\n{linha}{primeira_visita}\n\n"
    "Responda com o número:\n1 - Confirmar\n2 - Remarcar\n3 - Cancelar"
)
MODELO_ANIVERSARIO = (
    "Feliz aniversário, {nome}! 🎉 Toda a equipe da {clinica} deseja um novo ano cheio de saúde e alegria. 💚"
)
LIMITE_TEXTO_ANIVERSARIO = 1000  # RN-DP-02
JANELA_RESPOSTA = timedelta(hours=72)


# ---------------------------------------------------------------------------
# Quando enviar o lembrete
# ---------------------------------------------------------------------------
def _dias_abertos(conn, clinic_id) -> set[int]:
    return {r[0] for r in conn.execute(
        "select weekday from clinic_hours where clinic_id = %s and enabled", (clinic_id,)).fetchall()}


def _feriados(conn, clinica: dict, de: date, ate: date) -> set[date]:
    """Dias em que a clínica toda está bloqueada por pelo menos 8 h (feriado, recesso)."""
    tz = clinica["tz"]
    dias: set[date] = set()
    for ini, fim in conn.execute(
        """select starts_at, ends_at from schedule_blocks
           where clinic_id = %s and professional_id is null and ends_at - starts_at >= interval '8 hours'
             and starts_at < %s and ends_at > %s""",
        (clinica["id"], datetime.combine(ate + timedelta(days=1), datetime.min.time(), tz),
         datetime.combine(de, datetime.min.time(), tz)),
    ).fetchall():
        d, ultimo = ini.astimezone(tz).date(), (fim.astimezone(tz) - timedelta(seconds=1)).date()
        while d <= ultimo:
            dias.add(d)
            d += timedelta(days=1)
    return dias


def horario_do_lembrete(conn, clinica: dict, inicio_consulta: datetime, agora: datetime) -> datetime | None:
    from app.agenda.servico import ja_confirmada  # import aqui para evitar import circular

    if ja_confirmada(clinica, inicio_consulta, agora):  # RN-AG-19 (D129): já entra confirmada, nada a confirmar
        return None
    regras, tz = clinica["regras"], clinica["tz"]
    dia_c = inicio_consulta.astimezone(tz).date()
    dia = R.dia_do_lembrete(dia_c, _dias_abertos(conn, clinica["id"]),
                            _feriados(conn, clinica, dia_c - timedelta(days=30), dia_c), regras.lembrete_dias_uteis)
    momento = datetime.combine(dia, R.hora(regras.lembrete_hora), tzinfo=tz)
    if momento <= agora or momento >= inicio_consulta:  # RN-MS-03: já passou → a confirmação já cobre
        return None
    return momento


def agendar_lembrete(conn, clinica: dict, consulta: dict, agora: datetime,
                     *, primeira_visita: bool | None = None) -> datetime | None:
    if sem_avisos(conn, consulta):  # RN-TR-13: tratamento com lembrete desligado
        return None
    momento = horario_do_lembrete(conn, clinica, consulta["starts_at"], agora)
    if momento is None:
        return None
    eh_1a = primeira_visita if primeira_visita is not None else eh_primeira_visita(conn, clinica["id"], consulta["patient_id"])
    extra = bloco_primeira_visita(clinica, incluir_endereco=True) if eh_1a else ""
    texto = MODELO_LEMBRETE.format(
        nome=primeiro_nome(consulta["paciente"]),
        clinica=clinica["name"],
        quando=quando(consulta["starts_at"], clinica["tz"]),
        primeira_visita=f"\n{extra}" if extra else "",
        **palavras(clinica, consulta),
    )
    conn.execute(
        """insert into outbound_messages (clinic_id, patient_id, appointment_id, kind, body, scheduled_for)
           values (%s, %s, %s, 'lembrete', %s, %s)""",
        (clinica["id"], consulta["patient_id"], consulta["id"], texto, momento),
    )
    return momento


# ---------------------------------------------------------------------------
# Resposta do paciente ("1", "2", "PARAR"...) — sem IA
# ---------------------------------------------------------------------------
def _lembrete_respondido(conn, clinic_id, conversa_id, agora: datetime) -> dict | None:
    """O lembrete só vale se for a ÚLTIMA mensagem que enviamos nesta conversa (senão o "1" pode ser outra coisa)."""
    ultima = conn.execute(
        """select external_id from messages where conversation_id = %s and direction = 'out' and author <> 'sistema'
           order by created_at desc limit 1""",
        (conversa_id,),
    ).fetchone()
    if not ultima or not ultima[0]:
        return None
    return conn.cursor(row_factory=dict_row).execute(
        """select id, appointment_id, sent_at from outbound_messages
           where clinic_id = %s and kind = 'lembrete' and external_id = %s and sent_at > %s""",
        (clinic_id, ultima[0], agora - JANELA_RESPOSTA),
    ).fetchone()


def escolher_opcoes_remarcacao(slots: list[dict], consulta_inicio: datetime, tz, limite: int = 3) -> list[dict]:
    """Escolhe até `limite` horários livres bem distribuídos, priorizando dias distintos e turno próximo ao atual."""
    if limite <= 0 or not slots:
        return []
    atual_local = consulta_inicio.astimezone(tz)
    dia_atual = atual_local.date()
    min_atual = atual_local.hour * 60 + atual_local.minute

    def _minutos(s: dict) -> int:
        loc = s["starts_at"].astimezone(tz)
        return loc.hour * 60 + loc.minute

    candidatos = [s for s in slots if s["starts_at"] != consulta_inicio]
    if not candidatos:
        return []

    outros_dias = [s for s in candidatos if s["starts_at"].astimezone(tz).date() != dia_atual]
    por_dia: dict[date, list[dict]] = {}
    for s in outros_dias:
        por_dia.setdefault(s["starts_at"].astimezone(tz).date(), []).append(s)

    escolhidos: list[dict] = []
    usados: set[tuple] = set()
    for dia in sorted(por_dia):
        if len(escolhidos) >= limite:
            break
        melhor = min(
            por_dia[dia],
            key=lambda s: (abs(_minutos(s) - min_atual), not s.get("preferido", False), s["starts_at"]),
        )
        escolhidos.append(melhor)
        usados.add((melhor["starts_at"], melhor.get("professional_id")))

    if len(escolhidos) < limite:
        restantes = [s for s in candidatos if (s["starts_at"], s.get("professional_id")) not in usados]
        # Prioriza opções com pelo menos 2 h de distância das já escolhidas no mesmo dia
        espacados = [
            s for s in restantes
            if all(abs((s["starts_at"] - e["starts_at"]).total_seconds()) >= 7200 for e in escolhidos)
        ]
        for s in espacados + [r for r in restantes if r not in espacados]:
            if len(escolhidos) >= limite:
                break
            chave = (s["starts_at"], s.get("professional_id"))
            if chave not in usados:
                escolhidos.append(s)
                usados.add(chave)

    return sorted(escolhidos, key=lambda s: s["starts_at"])


def montar_resposta_remarcacao(clinica: dict, nome_paciente: str | None, consulta: dict, opcoes: list[dict]) -> str:
    nome = primeiro_nome(nome_paciente)
    p = palavras(clinica, consulta)
    sua = p["Sua"].lower()
    tz = clinica["tz"]
    mesmo_prof = all(o.get("profissional") == consulta["profissional"] for o in opcoes)
    cabecalho = (
        f"Sem problemas, {nome}! Separei algumas opções livres com {consulta['profissional']} "
        f"para remarcar {sua} {p['atendimento']}:"
        if mesmo_prof
        else f"Sem problemas, {nome}! Separei algumas opções livres para remarcar {sua} {p['atendimento']}:"
    )
    linhas = [
        f"• {quando(o['starts_at'], tz)}" + ("" if mesmo_prof else f" ({o['profissional']})")
        for o in opcoes
    ]
    return (
        f"{cabecalho}\n\n"
        + "\n".join(linhas)
        + "\n\nQual dessas fica melhor para você? (Se preferir outro dia ou horário, é só me dizer!)"
    )


def _sugerir_remarcacao(conn, clinica: dict, paciente: dict, consulta: dict, agora: datetime) -> str | None:
    from app.agenda import servico

    tz = clinica["tz"]
    hoje = agora.astimezone(tz).date()
    fim = max(hoje, consulta["starts_at"].astimezone(tz).date()) + timedelta(days=14)
    tel = paciente.get("phone")

    slots: list[dict] = []
    try:
        slots = servico.horarios_livres(
            conn, clinica["id"], consulta["service_id"], hoje, fim,
            professional_id=consulta["professional_id"], telefone=tel, agora=agora, limite=80,
        )
    except AgendaError:
        slots = []

    opcoes = escolher_opcoes_remarcacao(slots, consulta["starts_at"], tz, limite=3)
    if not opcoes:
        try:
            livres_geral = servico.horarios_livres(
                conn, clinica["id"], consulta["service_id"], hoje, fim,
                professional_id=None, telefone=tel, agora=agora, limite=80,
            )
            opcoes = escolher_opcoes_remarcacao(livres_geral, consulta["starts_at"], tz, limite=3)
        except AgendaError:
            opcoes = []

    if not opcoes:
        return None
    return montar_resposta_remarcacao(clinica, paciente.get("name"), consulta, opcoes)


def tratar_resposta(conn, clinica: dict, paciente: dict, conversa: dict, texto: str, agora: datetime) -> str | None:
    """Se a mensagem é resposta direta ("1" confirmar, "2" sugerir horários de remarcação ou "PARAR"), resolve aqui.
    Devolve None quando a Ísis (ou a recepção) deve cuidar — inclusive "3 - Cancelar"."""
    nome = primeiro_nome(paciente.get("name"))
    if R.pediu_para_sair(texto):
        conn.execute("update patients set optout_disparos = true where id = %s", (paciente["id"],))
        return (f"Tudo bem, {nome}. Você não vai mais receber mensagens de felicitação da {clinica['name']}. "
                "Os lembretes da sua agenda continuam chegando normalmente.")

    acao = R.resposta_ao_lembrete(texto)
    if acao not in ("confirmar", "remarcar"):
        return None

    # D79 / modo humano: com a assistente pausada, só "1" (confirmar) e "PARAR" saem automáticos; "2" vai para a equipe
    pausada_wpp = conversa.get("channel") == "whatsapp" and bool((clinica.get("settings") or {}).get("isis_pausada_whatsapp"))
    if acao == "remarcar" and (conversa.get("status") == "humano" or pausada_wpp):
        return None

    lembrete = _lembrete_respondido(conn, clinica["id"], conversa["id"], agora)
    if not lembrete or not lembrete["appointment_id"]:
        return None
    from app.agenda import servico  # import aqui: servico também importa este módulo (via avisos)

    try:
        c = servico.detalhar(conn, clinica["id"], lembrete["appointment_id"])
    except AgendaError:
        return None

    if acao == "remarcar":
        if c["status"] not in ("agendada", "confirmada"):
            return None
        return _sugerir_remarcacao(conn, clinica, paciente, c, agora)

    try:
        if c["status"] == "agendada":
            c = servico.mudar_status(conn, clinica["id"], appointment_id=c["id"], novo="confirmada",
                                     ator="paciente", telefone=paciente["phone"])
        elif c["status"] != "confirmada":
            return None  # cancelada/realizada: a Ísis explica
    except AgendaError:
        return None
    avisar(conn, clinica["id"], "agenda", c["id"])
    p = palavras(clinica, c)
    base = f"Obrigada, {nome}! {p['Sua']} {p['atendimento']} de {quando(c['starts_at'], clinica['tz'])} está confirmad{p['o']} ✅ Até lá!"
    if eh_primeira_visita(conn, clinica["id"], paciente["id"]) and (extra := bloco_primeira_visita(clinica, incluir_endereco=True)):
        return f"{base}\n\n{extra}"
    return base


# ---------------------------------------------------------------------------
# Aniversário
# ---------------------------------------------------------------------------
def texto_aniversario(settings: dict | None) -> str:
    return ((settings or {}).get("aniversario_texto") or MODELO_ANIVERSARIO)[:LIMITE_TEXTO_ANIVERSARIO]


def montar_aniversario(texto: str, nome: str | None, clinica: str) -> str:
    """RN-DP-02: variáveis {nome} (primeiro nome) e {clinica}. Usa replace para não quebrar com outras chaves."""
    return texto.replace("{nome}", primeiro_nome(nome)).replace("{clinica}", clinica)


def gerar_aniversarios(conn, agora: datetime) -> int:
    """Coloca na fila a mensagem de aniversário de hoje (1× por ano por paciente, graças ao dedupe_key)."""
    from app.agenda.servico import carregar_clinica

    total = 0
    ids = [r[0] for r in conn.execute(
        "select id from clinics where status = 'ativa' and coalesce((settings->>'aniversario_ativo')::boolean, false)"
    ).fetchall()]
    for cid in ids:
        clinica = carregar_clinica(conn, cid)
        regras, local = clinica["regras"], agora.astimezone(clinica["tz"])
        if local.time() < R.hora(regras.aniversario_hora):
            continue
        hoje = local.date()
        datas = [hoje.month * 100 + hoje.day]
        if R.faz_aniversario(date(2000, 2, 29), hoje) and hoje.day == 28:
            datas.append(229)
        texto = texto_aniversario(clinica["settings"])
        for pid, nome in conn.execute(
            """select id, name from patients where clinic_id = %s and birth_date is not null and not optout_disparos
                 and (extract(month from birth_date) * 100 + extract(day from birth_date))::int = any(%s)""",
            (cid, datas),
        ).fetchall():
            r = conn.execute(
                """insert into outbound_messages (clinic_id, patient_id, kind, body, scheduled_for, dedupe_key)
                   values (%s, %s, 'aniversario', %s, %s, %s)
                   on conflict (clinic_id, kind, dedupe_key) where dedupe_key is not null do nothing returning id""",
                (cid, pid, montar_aniversario(texto, nome, clinica["name"]), agora, f"{pid}:{hoje.year}"),
            ).fetchone()
            if r:
                total += 1
        if total:
            avisar(conn, cid, "mensagens")
    return total
