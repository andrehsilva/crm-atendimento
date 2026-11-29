"""Widget público de agendamento no site da clínica (Issue #11).

Permite que o visitante do site informe obrigatoriamente **nome completo + telefone/WhatsApp** e converse
com a assistente (Ísis) para tirar dúvidas e marcar um horário direto pela página, quando a clínica ativa
essa opção em Configurações › Site.

Cuidados de segurança (como o telefone no site não tem verificação por SMS):
- Token de sessão assinado com HMAC-SHA256 (`cid`, `pid`, `cvid`, `desde`, `exp`): o cliente nunca lê
  histórico anterior daquele telefone — só mensagens criadas a partir da abertura desta sessão.
- Modo público seguro na Ísis (`_widget_publico=True`): não expõe consultas futuras/tratamentos existentes
  daquele número no prompt e desabilita `minhas_consultas`, `preparar_remarcacao` e `preparar_cancelamento`
  (remarcar/cancelar exige falar pelo WhatsApp autenticado da clínica).
- Limite de requisições por IP em memória para evitar abuso e gasto indevido de tokens.
"""

import base64
import hashlib
import hmac
import json
import threading
import time
from datetime import UTC, datetime
from uuid import UUID

from psycopg.rows import dict_row

from app.agenda import servico
from app.agenda.erros import AgendaError
from app.config import get_settings
from app.core.telefone import TelefoneInvalido, normalizar_telefone
from app.painel import chat
from app.painel.avisos import primeiro_nome

TTL_SESSAO_S = 86400  # 24 h
_trava_ip = threading.Lock()
_janelas_ip: dict[str, list[float]] = {}


def limpar_limitador() -> None:
    with _trava_ip:
        _janelas_ip.clear()


def verificar_limite_ip(ip: str, acao: str, maximo: int, janela_s: int) -> None:
    agora = time.monotonic()
    chave = f"{acao}:{ip or 'local'}"
    with _trava_ip:
        lista = [t for t in _janelas_ip.get(chave, []) if agora - t < janela_s]
        if len(lista) >= maximo:
            raise AgendaError("LIMITE_EXCEDIDO", "Muitas tentativas em pouco tempo. Aguarde um instante ou chame no WhatsApp.")
        lista.append(agora)
        _janelas_ip[chave] = lista


def _segredo() -> bytes:
    s = get_settings()
    base = (
        getattr(s, "ia_chave_mestra", "")
        or getattr(s, "waha_webhook_hmac_key", "")
        or getattr(s, "supabase_service_role_key", "")
        or "isis-widget-dev-secret"
    )
    return hashlib.sha256(f"widget-site:{base}".encode()).digest()


def assinar_token(dados: dict) -> str:
    corpo = base64.urlsafe_b64encode(json.dumps(dados, separators=(",", ":")).encode()).rstrip(b"=").decode("ascii")
    assinatura = hmac.new(_segredo(), corpo.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(assinatura).rstrip(b"=").decode("ascii")
    return f"{corpo}.{sig_b64}"


def ler_token(token: str, clinic_id: UUID) -> dict:
    if not token or "." not in token:
        raise AgendaError("NAO_AUTORIZADO", "Sessão inválida. Preencha seu nome e telefone novamente.")
    corpo, sig_b64 = token.split(".", 1)
    esperada = base64.urlsafe_b64encode(
        hmac.new(_segredo(), corpo.encode("ascii"), hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(sig_b64, esperada):
        raise AgendaError("NAO_AUTORIZADO", "Sessão inválida. Preencha seu nome e telefone novamente.")
    try:
        pad = "=" * (-len(corpo) % 4)
        dados = json.loads(base64.urlsafe_b64decode((corpo + pad).encode("ascii")).decode())
    except Exception as e:  # noqa: BLE001
        raise AgendaError("NAO_AUTORIZADO", "Sessão inválida.") from e
    if dados.get("cid") != str(clinic_id) or int(dados.get("exp", 0)) < int(time.time()):
        raise AgendaError("NAO_AUTORIZADO", "Sua sessão expirou. Informe nome e telefone novamente para continuar.")
    return dados


def validar_nome_completo(nome: str) -> str:
    limpo = " ".join((nome or "").strip().split())
    partes = [p for p in limpo.split(" ") if len(p) >= 2]
    if len(limpo) < 4 or len(partes) < 2:
        raise AgendaError("DADOS_INVALIDOS", "Informe seu nome e sobrenome para continuar.")
    return limpo[:160]


def iniciar_sessao(conn, clinic_id: UUID, nome: str, telefone: str) -> dict:
    clinica = servico.carregar_clinica(conn, clinic_id)
    nome_limpo = validar_nome_completo(nome)
    try:
        tel = normalizar_telefone(telefone)
    except TelefoneInvalido as e:
        raise AgendaError("TELEFONE_INVALIDO", "Informe um WhatsApp/telefone válido com DDD.") from e

    # Se o paciente já existir com nome salvo, obter_ou_criar_paciente preserva o nome original (segurança)
    paciente = servico.obter_ou_criar_paciente(conn, clinic_id, tel, nome_limpo, origem="web")
    conversa = chat._conversa(conn, clinic_id, paciente["id"], "web")
    agora_banco: datetime = conn.execute("select clock_timestamp()").fetchone()[0]
    agora_ts = agora_banco.timestamp()

    token = assinar_token(
        {
            "cid": str(clinic_id),
            "pid": str(paciente["id"]),
            "cvid": str(conversa["id"]),
            "nome": nome_limpo,
            "desde": agora_ts,
            "exp": int(time.time()) + TTL_SESSAO_S,
        }
    )
    cfg = clinica.get("settings") or {}
    return {
        "token": token,
        "clinica": clinica["name"],
        "assistente": cfg.get("nome_assistente") or "Ísis",
        "primeiro_nome": primeiro_nome(nome_limpo),
        "status": conversa["status"],
        "mensagens": [],
    }


def _mensagens_da_sessao(conn, conversa_id: UUID, desde: datetime) -> list[dict]:
    rows = conn.cursor(row_factory=dict_row).execute(
        """select id, direction, author, content, created_at
           from messages
           where conversation_id = %s and created_at >= %s and author <> 'sistema'
           order by created_at asc limit 80""",
        (conversa_id, desde),
    ).fetchall()
    return [
        {
            "id": str(r["id"]),
            "direction": r["direction"],
            "author": r["author"],
            "content": r["content"],
            "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
        }
        for r in rows
    ]


def listar_mensagens(conn, clinic_id: UUID, token: str) -> dict:
    sessao = ler_token(token, clinic_id)
    cvid = UUID(sessao["cvid"])
    desde = datetime.fromtimestamp(float(sessao["desde"]), tz=UTC)
    row = conn.execute("select status from conversations where clinic_id = %s and id = %s", (clinic_id, cvid)).fetchone()
    if not row:
        raise AgendaError("NAO_AUTORIZADO", "Conversa não encontrada.")
    return {"status": row[0], "mensagens": _mensagens_da_sessao(conn, cvid, desde)}


def enviar_mensagem(conn, clinic_id: UUID, token: str, texto: str) -> dict:
    sessao = ler_token(token, clinic_id)
    msg_limpa = (texto or "").strip()
    if not msg_limpa:
        raise AgendaError("DADOS_INVALIDOS", "Escreva uma mensagem.")
    clinica = servico.carregar_clinica(conn, clinic_id)
    pid, cvid = UUID(sessao["pid"]), UUID(sessao["cvid"])
    desde = datetime.fromtimestamp(float(sessao["desde"]), tz=UTC)

    cur = conn.cursor(row_factory=dict_row)
    paciente = cur.execute("select * from patients where clinic_id = %s and id = %s", (clinic_id, pid)).fetchone()
    conversa = cur.execute("select * from conversations where clinic_id = %s and id = %s", (clinic_id, cvid)).fetchone()
    if not paciente or not conversa:
        raise AgendaError("NAO_AUTORIZADO", "Sessão inválida.")

    # Metadados efêmeros para isolar o histórico e restringir ferramentas sensíveis no widget público
    paciente = {**paciente, "_widget_publico": True, "_nome_informado": sessao.get("nome")}
    conversa = {**conversa, "_widget_publico": True, "_widget_desde": desde}

    chat.processar(conn, clinica, paciente, conversa, msg_limpa)
    st = conn.execute("select status from conversations where id = %s", (cvid,)).fetchone()
    return {
        "status": st[0] if st else conversa["status"],
        "mensagens": _mensagens_da_sessao(conn, cvid, desde),
    }
