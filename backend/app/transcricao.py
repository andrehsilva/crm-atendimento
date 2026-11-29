"""Transcrição de áudio do WhatsApp (Etapa 13B — D67 + Issue #7: ativação e chave por clínica).

Ordem de prioridade para transcrever áudio de uma clínica (quando `aceitar_audio` está ligado):
1. Chave própria de transcrição cadastrada pela clínica em Configurações › Assistente (OpenAI, Groq ou compatível),
   guardada criptografada (Fernet via `IA_CHAVE_MESTRA`) em `clinics.settings->'transcricao'`.
2. Reaproveitamento automático da chave OpenAI já cadastrada pela clínica em Inteligência Artificial (`clinic_ai`),
   quando `reaproveitar_ia` está marcado (padrão).
3. Chave global da plataforma (`TRANSCRICAO_API_KEY` no `.env`), quando configurada.
4. Sem nenhuma das três (ou `aceitar_audio = false`): devolve None e o WhatsApp pede gentilmente para escrever.
"""

import io
import logging
import math
import time
import wave
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from openai import OpenAI
from psycopg.types.json import Jsonb

from app import ia
from app.config import get_settings
from app.ia import USER_AGENT, explicar_erro

log = logging.getLogger("isis.transcricao")

PROVEDORES: dict[str, dict] = {
    "openai": {
        "nome": "OpenAI (GPT-4o Transcribe / Whisper)",
        "base_url": "https://api.openai.com/v1",
        "modelos": ["gpt-4o-mini-transcribe", "whisper-1", "gpt-4o-transcribe"],
        "padrao": "gpt-4o-mini-transcribe",
        "onde": "platform.openai.com › API keys",
    },
    "groq": {
        "nome": "Groq (Whisper Turbo — rápido e econômico)",
        "base_url": "https://api.groq.com/openai/v1",
        "modelos": ["whisper-large-v3-turbo", "whisper-large-v3"],
        "padrao": "whisper-large-v3-turbo",
        "onde": "console.groq.com › API Keys",
    },
    "outro": {
        "nome": "Outro compatível com OpenAI",
        "base_url": "",
        "modelos": ["whisper-1"],
        "padrao": "whisper-1",
        "onde": "painel do seu provedor",
    },
}

# Estimativa em US$ por minuto para registro no Uso da IA / teto mensal da clínica
PRECO_MINUTO_USD: dict[str, float] = {
    "gpt-4o-mini-transcribe": 0.003,
    "gpt-4o-transcribe": 0.006,
    "whisper-1": 0.006,
    "whisper-large-v3-turbo": 0.00067,
    "whisper-large-v3": 0.00185,
}


@dataclass
class ConfigTranscricao:
    origem: str        # "clinica" | "plataforma"
    modo: str          # "chave_propria" | "ia_openai" | "plataforma"
    provedor: str      # "openai" | "groq" | "outro" | "transcricao"
    modelo: str
    base_url: str
    api_key: str
    usd_minuto: float


def configurada() -> bool:
    """Indica se há chave global de transcrição configurada no `.env` da plataforma."""
    return bool(get_settings().transcricao_api_key)


def custo(segundos: int, usd_minuto: float | None = None) -> Decimal:
    """Cobrança por minuto, arredondada para cima por segundo (como a maioria dos provedores)."""
    taxa = get_settings().transcricao_usd_minuto if usd_minuto is None else usd_minuto
    minutos = Decimal(max(1, segundos)) / Decimal(60)
    return (minutos * Decimal(str(taxa))).quantize(Decimal("0.000001"))


def _segundos(dados: bytes, informado: int | None) -> int:
    # Sem a duração no aviso do WhatsApp: estima pelo tamanho (áudio do WhatsApp ≈ 2 KB por segundo)
    return informado if informado and informado > 0 else max(1, math.ceil(len(dados) / 2000))


def _settings_clinica(conn, clinic_id: UUID) -> dict:
    r = conn.execute("select settings from clinics where id = %s", (clinic_id,)).fetchone()
    return (r[0] if r and r[0] else {})


def _decifrar_texto(cifra_ascii: str | None) -> str | None:
    if not cifra_ascii:
        return None
    try:
        return ia.decifrar(cifra_ascii.encode("ascii"))
    except (ia.ChaveMestraAusente, ValueError):
        return None


def _ia_openai_da_clinica(conn, clinic_id: UUID) -> ia.ConfigIA | None:
    cfg_ia = ia.config_da_clinica(conn, clinic_id)
    if isinstance(cfg_ia, ia.ConfigIA) and cfg_ia.origem == "clinica" and cfg_ia.provedor == "openai":
        return cfg_ia
    return None


def config_da_clinica(conn, clinic_id: UUID, settings_clinica: dict | None = None) -> ConfigTranscricao | None:
    """Resolve qual configuração de transcrição a clínica usa no momento (própria, OpenAI da clínica ou plataforma)."""
    cfg_geral = settings_clinica if settings_clinica is not None else _settings_clinica(conn, clinic_id)
    tr = (cfg_geral or {}).get("transcricao") or {}

    # 1) Chave própria de transcrição cadastrada na clínica
    prov = tr.get("provedor")
    if tr.get("chave_cifrada") and prov in PROVEDORES:
        chave = _decifrar_texto(tr.get("chave_cifrada"))
        if chave:
            base = (tr.get("base_url") or "").strip() if prov == "outro" else PROVEDORES[prov]["base_url"]
            modelo = (tr.get("modelo") or PROVEDORES[prov]["padrao"]).strip()
            if base and modelo:
                preco = PRECO_MINUTO_USD.get(modelo, 0.006)
                return ConfigTranscricao("clinica", "chave_propria", prov, modelo, base, chave, preco)

    # 2) Reaproveitar chave OpenAI já salva em Inteligência Artificial da clínica
    if tr.get("reaproveitar_ia", True) is not False:
        ia_openai = _ia_openai_da_clinica(conn, clinic_id)
        if ia_openai:
            modelo = (tr.get("modelo") if prov == "openai" and tr.get("modelo") else PROVEDORES["openai"]["padrao"]).strip()
            preco = PRECO_MINUTO_USD.get(modelo, 0.003)
            return ConfigTranscricao("clinica", "ia_openai", "openai", modelo, PROVEDORES["openai"]["base_url"], ia_openai.api_key, preco)

    # 3) Chave global da plataforma (.env)
    if configurada():
        s = get_settings()
        return ConfigTranscricao("plataforma", "plataforma", "transcricao", s.transcricao_modelo,
                                 s.transcricao_base_url, s.transcricao_api_key, s.transcricao_usd_minuto)

    return None


def ativa_na_clinica(conn, clinica: dict) -> bool:
    """A transcrição está pronta para rodar nesta clínica?"""
    cfg_geral = clinica.get("settings") or {}
    if cfg_geral.get("aceitar_audio") is False:
        return False
    return config_da_clinica(conn, clinica["id"], cfg_geral) is not None


def estado_publico(conn, clinic_id: UUID) -> dict:
    """Estado seguro para a tela de Configurações › Assistente (a chave nunca volta, só os 4 últimos caracteres)."""
    cfg_geral = _settings_clinica(conn, clinic_id)
    aceitar = cfg_geral.get("aceitar_audio", True) is not False
    tr = cfg_geral.get("transcricao") or {}
    tem_chave = bool(tr.get("chave_cifrada"))
    chave_ok = bool(_decifrar_texto(tr.get("chave_cifrada"))) if tem_chave else False
    reaproveitar = tr.get("reaproveitar_ia", True) is not False
    ia_openai = _ia_openai_da_clinica(conn, clinic_id) is not None
    atual = config_da_clinica(conn, clinic_id, cfg_geral)
    prov = tr.get("provedor") if tr.get("provedor") in PROVEDORES else ("openai" if ia_openai else "groq")
    modelo = (tr.get("modelo") or (atual.modelo if atual else PROVEDORES[prov]["padrao"])).strip()
    s = get_settings()
    return {
        "aceitar_audio": aceitar,
        "ativa": bool(aceitar and atual is not None),
        "origem": atual.origem if atual else None,
        "modo": atual.modo if atual else None,
        "provedor": prov,
        "modelo": modelo,
        "base_url": tr.get("base_url") or "",
        "tem_chave": tem_chave,
        "chave_final": tr.get("chave_final") if tem_chave else None,
        "chave_ilegivel": bool(tem_chave and not chave_ok),
        "reaproveitar_ia": reaproveitar,
        "ia_openai_disponivel": ia_openai,
        "plataforma_configurada": configurada(),
        "max_segundos": getattr(s, "transcricao_max_s", 120),
        "provedores": [
            {"id": k, "nome": v["nome"], "onde": v["onde"], "modelos": v["modelos"], "padrao": v["padrao"]}
            for k, v in PROVEDORES.items()
        ],
    }


def salvar_da_clinica(
    conn,
    clinic_id: UUID,
    *,
    aceitar_audio: bool,
    reaproveitar_ia: bool = True,
    provedor: str | None = None,
    modelo: str | None = None,
    base_url: str | None = None,
    chave: str | None = None,
) -> None:
    """Salva ativação e (opcionalmente) provedor/modelo/chave própria de transcrição da clínica."""
    cfg_geral = _settings_clinica(conn, clinic_id)
    atual = dict(cfg_geral.get("transcricao") or {})
    atual["reaproveitar_ia"] = reaproveitar_ia

    if provedor:
        if provedor not in PROVEDORES:
            raise ValueError("Provedor de transcrição desconhecido.")
        mod_limpo = (modelo or PROVEDORES[provedor]["padrao"]).strip()
        if not mod_limpo or len(mod_limpo) > 120 or any(ch.isspace() for ch in mod_limpo):
            raise ValueError("Escreva o nome do modelo de transcrição, sem espaços.")
        url_limpa = (base_url or "").strip().rstrip("/")
        if provedor == "outro":
            if not url_limpa.startswith(("https://", "http://")):
                raise ValueError("Informe o endereço da API começando com https://.")
            atual["base_url"] = url_limpa
        else:
            atual.pop("base_url", None)

        if chave is not None and chave.strip():
            ch = chave.strip()
            if len(ch) < 8 or any(c.isspace() for c in ch):
                raise ValueError("Essa chave parece incompleta. Copie a chave inteira, sem espaços.")
            atual["chave_cifrada"] = ia.cifrar(ch).decode("ascii")
            atual["chave_final"] = ia.final_da_chave(ch)
        elif atual.get("chave_cifrada") and atual.get("provedor") and atual.get("provedor") != provedor:
            raise ValueError("Trocou de provedor: cole a chave do novo provedor ou apague a chave anterior.")

        atual["provedor"] = provedor
        atual["modelo"] = mod_limpo

    conn.execute(
        "update clinics set settings = coalesce(settings, '{}'::jsonb) || %s, updated_at = now() where id = %s",
        (Jsonb({"aceitar_audio": aceitar_audio, "transcricao": atual}), clinic_id),
    )


def remover_chave(conn, clinic_id: UUID) -> None:
    cfg_geral = _settings_clinica(conn, clinic_id)
    atual = dict(cfg_geral.get("transcricao") or {})
    for k in ("chave_cifrada", "chave_final", "base_url"):
        atual.pop(k, None)
    conn.execute(
        "update clinics set settings = coalesce(settings, '{}'::jsonb) || %s, updated_at = now() where id = %s",
        (Jsonb({"transcricao": atual}), clinic_id),
    )


def _wav_silencio() -> bytes:
    """Gera 0,25 s de áudio WAV PCM 8 kHz mono válido para testar conexão sem arquivos externos."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 2000)
    return buf.getvalue()


def para_teste(
    conn,
    clinic_id: UUID,
    provedor: str | None,
    modelo: str | None,
    base_url: str | None,
    chave: str | None,
) -> ConfigTranscricao | None:
    if chave and chave.strip():
        prov = provedor or "openai"
        if prov not in PROVEDORES:
            raise ValueError("Escolha um provedor válido.")
        mod = (modelo or PROVEDORES[prov]["padrao"]).strip()
        if not mod or any(ch.isspace() for ch in mod):
            raise ValueError("Informe o modelo sem espaços.")
        url = (base_url or "").strip().rstrip("/") if prov == "outro" else PROVEDORES[prov]["base_url"]
        if not url.startswith(("https://", "http://")):
            raise ValueError("Informe o endereço da API começando com https://.")
        return ConfigTranscricao("clinica", "chave_propria", prov, mod, url, chave.strip(), PRECO_MINUTO_USD.get(mod, 0.006))

    atual = config_da_clinica(conn, clinic_id)
    if atual and provedor and provedor in PROVEDORES and modelo and modelo.strip():
        # Permite testar troca de modelo mantendo a chave salva do mesmo provedor
        if atual.provedor == provedor:
            return ConfigTranscricao(atual.origem, atual.modo, provedor, modelo.strip(), atual.base_url, atual.api_key, atual.usd_minuto)
    return atual


def testar(cfg: ConfigTranscricao) -> dict:
    """Envia 0,25 s de áudio silencioso ao endpoint de transcrição para confirmar chave e modelo."""
    inicio = time.perf_counter()
    try:
        cliente = OpenAI(api_key=cfg.api_key, base_url=cfg.base_url, timeout=30, max_retries=1,
                         default_headers={"User-Agent": USER_AGENT})
        cliente.audio.transcriptions.create(model=cfg.modelo, language="pt",
                                            file=("teste.wav", _wav_silencio(), "audio/wav"))
        return {"ok": True, "ms": round((time.perf_counter() - inicio) * 1000)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detalhe": explicar_erro(e)}


def transcrever(conn, clinic_id: UUID, conversa_id: UUID, dados: bytes, mime: str | None, duracao_s: int | None) -> str | None:
    cfg = config_da_clinica(conn, clinic_id)
    if cfg is None:
        return None
    segundos = _segundos(dados, duracao_s)
    inicio = time.perf_counter()
    texto, erro = None, None
    try:
        cliente = OpenAI(api_key=cfg.api_key, base_url=cfg.base_url, timeout=60, max_retries=1,
                         default_headers={"User-Agent": USER_AGENT})
        r = cliente.audio.transcriptions.create(model=cfg.modelo, language="pt",
                                                file=("audio.ogg", dados, mime or "audio/ogg"))
        texto = (getattr(r, "text", "") or "").strip() or None
    except Exception as e:  # noqa: BLE001 — nunca derruba o atendimento
        erro = explicar_erro(e)
        log.warning("falha na transcrição: %s", erro)
    conn.execute(
        """insert into agent_runs (clinic_id, conversation_id, input, tools, output, latency_ms, error,
                                   provider, model, origem, tipo, audio_segundos, custo_usd)
           values (%s, %s, '[áudio]', %s, %s, %s, %s, %s, %s, %s, 'transcricao', %s, %s)""",
        (clinic_id, conversa_id, Jsonb([]), texto or "", round((time.perf_counter() - inicio) * 1000), erro,
         cfg.provedor, cfg.modelo, cfg.origem, segundos, custo(segundos, cfg.usd_minuto) if texto else None))
    return texto
