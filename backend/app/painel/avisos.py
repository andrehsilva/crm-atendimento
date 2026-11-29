"""Mensagens automáticas da agenda (RN-MS-01, D18): entram na fila de saída.

O envio pelo WhatsApp é feito por app/mensagens/envio.py (Etapa 6). Ao marcar ou remarcar,
também fica agendado o lembrete do dia útil anterior (RN-MS-02).
"""

from datetime import UTC, datetime
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from app import segmentos
from app.eventos import avisar

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]

MODELOS = {
    "confirmacao": (
        "Olá, {nome}! {Sua} {atendimento} na {clinica} está marcad{o} ✅\n\n"
        "📅 {quando}\n{linha}\n📍 {endereco}{primeira_visita}{lembrete}{confirmada}\n\n"
        "Precisa remarcar ou cancelar? É só me chamar por aqui."
    ),
    "remarcacao": (
        "Olá, {nome}! {Sua} {atendimento} na {clinica} foi remarcad{o} 🔄\n\n"
        "Antes: {antes}\nAgora: 📅 {quando}\n{linha}{lembrete}{confirmada}"
    ),
    "cancelamento": (
        "Olá, {nome}. {Sua} {atendimento} de {quando} com {profissional} na {clinica} foi cancelad{o}.\n\n"
        "Quando quiser marcar uma nova data, é só me chamar. 💚"
    ),
}


def link_maps_endereco(endereco: str | None) -> str | None:
    """Gera link de busca do Google Maps a partir do endereço quando a clínica não cadastrou link próprio."""
    end = (endereco or "").strip()
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(end)}" if end else None


def link_maps(clinica: dict) -> str | None:
    """Link do Google Maps da clínica: usa o cadastrado nas configurações ou gera pelo endereço."""
    cfg = clinica.get("settings") or {}
    proprio = (cfg.get("maps_url") or "").strip()
    if proprio:
        return proprio
    return link_maps_endereco(clinica.get("address"))


def orientacao_primeira_visita(clinica: dict) -> str | None:
    cfg = clinica.get("settings") or {}
    texto = (cfg.get("orientacao_primeira_visita") or "").strip()
    return texto or None


def bloco_primeira_visita(clinica: dict, *, incluir_endereco: bool = True) -> str:
    """Linhas extras para paciente de 1ª visita (endereço opcional, link clicável do Maps e orientações)."""
    linhas: list[str] = []
    end = (clinica.get("address") or "").strip()
    if incluir_endereco and end:
        linhas.append(f"📍 {end}")
    if url := link_maps(clinica):
        linhas.append(f"🗺️ Como chegar: {url}")
    if ori := orientacao_primeira_visita(clinica):
        linhas.append(f"ℹ️ {ori}")
    return "\n".join(linhas)


def eh_primeira_visita(conn, clinic_id, patient_id) -> bool:
    """Paciente novo = ainda não tem nenhum atendimento concluído ('realizada') na clínica."""
    r = conn.execute(
        "select 1 from appointments where clinic_id = %s and patient_id = %s and status = 'realizada' limit 1",
        (clinic_id, patient_id),
    ).fetchone()
    return r is None


def palavras(clinica: dict, consulta: dict) -> dict:
    """Palavras da clínica para as mensagens automáticas (Etapa 9): "Sua consulta" / "Seu atendimento" / "Sua sessão".
    Lembrete discreto (D41): a linha do serviço não cita o procedimento."""
    cfg = clinica.get("settings") or {}
    t = segmentos.termos(cfg)
    if segmentos.lembrete_discreto(cfg):
        linha = f"👤 com {consulta['profissional']}"
    else:
        linha = f"{segmentos.segmento_de(cfg).emoji} {consulta['procedimento']} com {consulta['profissional']}"
    return {"atendimento": t["atendimento"], "Sua": segmentos.cap(t["sua"]), "da_sua": t["da_sua"], "o": t["o"],
            "linha": linha}


def sem_avisos(conn, consulta: dict) -> bool:
    """D105/D106 (RN-TR-13): sessão de tratamento com 'confirmação e lembrete' desligados."""
    tid = consulta.get("treatment_id")
    if not tid:
        return False
    r = conn.execute("select not avisos_paciente from treatments where id = %s", (tid,)).fetchone()
    return bool(r and r[0])


def enfileirar_serie(conn, clinica: dict, consultas: list[dict], agora: datetime | None = None) -> None:
    """21B (RN-TR-07): série marcada de uma vez → UMA confirmação com todas as datas (não 4 mensagens seguidas).
    Cada sessão continua com o seu lembrete no dia anterior. Tratamento sem avisos (RN-TR-13): nada sai."""
    if not consultas or sem_avisos(conn, consultas[0]):
        return
    from app.mensagens.lembretes import agendar_lembrete  # import aqui para evitar import circular

    tz = clinica["tz"]
    c0 = consultas[0]
    primeira = eh_primeira_visita(conn, clinica["id"], c0["patient_id"])
    extra_1a = bloco_primeira_visita(clinica, incluir_endereco=False) if primeira else ""
    bloco_1a = f"\n{extra_1a}" if extra_1a else ""
    t = segmentos.termos(clinica.get("settings") or {})
    suas = "Suas" if t["genero"] == "f" else "Seus"
    datas = "\n".join(f"📅 {quando(c['starts_at'], tz)}" for c in consultas)
    texto = (f"Olá, {primeiro_nome(c0['paciente'])}! {suas} {len(consultas)} {t['atendimentos']} na {clinica['name']} "
             f"estão marcad{t['o']}s ✅\n\n{datas}\n{palavras(clinica, c0)['linha']}\n📍 {clinica.get('address') or ''}{bloco_1a}\n\n"
             "Precisa remarcar ou cancelar alguma? É só me chamar por aqui.")
    conn.execute(
        "insert into outbound_messages (clinic_id, patient_id, appointment_id, kind, body) values (%s, %s, %s, 'confirmacao', %s)",
        (clinica["id"], c0["patient_id"], c0["id"], texto))
    for c in consultas:
        agendar_lembrete(conn, clinica, c, agora or datetime.now(UTC), primeira_visita=primeira)
    avisar(conn, clinica["id"], "mensagens", c0["id"])


def quando(dt: datetime, tz: ZoneInfo) -> str:
    local = dt.astimezone(tz)
    return f"{DIAS[local.weekday()]}, {local:%d/%m} às {local:%H:%M}"


def primeiro_nome(nome: str | None) -> str:
    return (nome or "").split(" ")[0] or "tudo bem"


def enfileirar(conn, clinica: dict, consulta: dict, tipo: str, anterior: dict | None = None,
               agora: datetime | None = None) -> None:
    tz = clinica["tz"]
    lembrete = ""
    # RN-TR-13: sessão de tratamento sem avisos não ganha confirmação nem lembrete. Remarcação e cancelamento
    # continuam saindo: são mudanças que o paciente precisa saber.
    mudo = tipo in ("confirmacao", "remarcacao") and sem_avisos(conn, consulta)
    if mudo and tipo == "confirmacao":
        conn.execute(
            """update outbound_messages set status = 'cancelada'
               where clinic_id = %s and appointment_id = %s and status = 'agendada' and kind = 'lembrete'""",
            (clinica["id"], consulta["id"]))
        return
    if tipo in ("confirmacao", "remarcacao") and not mudo:  # avisa quando vem o lembrete (pedido do usuário, 22/11/2026)
        from app.mensagens.lembretes import horario_do_lembrete  # import aqui para evitar import circular

        momento = horario_do_lembrete(conn, clinica, consulta["starts_at"], agora or datetime.now(UTC))
        if momento:
            lembrete = f"\n🔔 Lembrete por aqui: {quando(momento, tz)}"
    # RN-AG-19 (D129): já entra confirmada → a mensagem é só o comprovante, sem pedir confirmação
    confirmada = ""
    if tipo in ("confirmacao", "remarcacao") and consulta.get("status") == "confirmada":
        confirmada = "\n✅ Já está confirmad{o}, não precisa confirmar.".format(**palavras(clinica, consulta))
    primeira: bool | None = None
    bloco_1a = ""
    if tipo == "confirmacao":
        primeira = eh_primeira_visita(conn, clinica["id"], consulta["patient_id"])
        if primeira and (extra_1a := bloco_primeira_visita(clinica, incluir_endereco=False)):
            bloco_1a = f"\n{extra_1a}"
    texto = MODELOS[tipo].format(
        primeira_visita=bloco_1a,
        lembrete=lembrete,
        confirmada=confirmada,
        nome=primeiro_nome(consulta["paciente"]),
        clinica=clinica["name"],
        quando=quando(consulta["starts_at"], tz),
        antes=quando(anterior["starts_at"], tz) if anterior else "",
        procedimento=consulta["procedimento"],
        profissional=consulta["profissional"],
        endereco=clinica.get("address") or "",
        **palavras(clinica, consulta),
    )
    # Uma consulta alterada antes do envio não deve gerar aviso velho (RN-MS-07)
    conn.execute(
        """update outbound_messages set status = 'cancelada'
           where clinic_id = %s and appointment_id = any(%s) and status = 'agendada' and kind = 'lembrete'""",
        (clinica["id"], [consulta["id"]] + ([anterior["id"]] if anterior else [])),
    )
    conn.execute(
        """insert into outbound_messages (clinic_id, patient_id, appointment_id, kind, body)
           values (%s, %s, %s, %s, %s)""",
        (clinica["id"], consulta["patient_id"], consulta["id"], tipo, texto),
    )
    if tipo in ("confirmacao", "remarcacao") and not mudo:
        from app.mensagens.lembretes import agendar_lembrete  # import aqui para evitar import circular

        agendar_lembrete(conn, clinica, consulta, agora or datetime.now(UTC), primeira_visita=primeira)
    avisar(conn, clinica["id"], "mensagens", consulta["id"])
