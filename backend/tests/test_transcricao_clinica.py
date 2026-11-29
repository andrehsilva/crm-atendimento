"""Issue #7 — ativação e chave de transcrição de áudio por clínica em Configurações › Assistente."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from app import ia, transcricao

CHAVE_MESTRA_TESTE = Fernet.generate_key().decode()


class ConnMemoria:
    """Conexão em memória para testar leitura/gravação de settings e agent_runs sem banco externo."""

    def __init__(self, settings: dict | None = None):
        self.settings: dict = dict(settings or {})
        self.runs: list[tuple] = []
        self._ultimo_select: tuple | None = None

    def execute(self, sql: str, params=None):
        s = " ".join(sql.lower().split())
        if s.startswith("select settings from clinics"):
            self._ultimo_select = (self.settings,)
        elif s.startswith("update clinics set settings"):
            novos = params[0].obj  # Jsonb(dict)
            self.settings = {**self.settings, **novos}
            self._ultimo_select = None
        elif s.startswith("insert into agent_runs"):
            self.runs.append(params)
            self._ultimo_select = None
        return self

    def fetchone(self):
        return self._ultimo_select


@pytest.fixture
def ambiente_sem_global(monkeypatch):
    monkeypatch.setattr(ia, "get_settings", lambda: SimpleNamespace(ia_chave_mestra=CHAVE_MESTRA_TESTE))
    monkeypatch.setattr(
        transcricao,
        "get_settings",
        lambda: SimpleNamespace(
            transcricao_api_key="",
            transcricao_base_url="https://api.openai.com/v1",
            transcricao_modelo="whisper-1",
            transcricao_usd_minuto=0.006,
            transcricao_max_s=120,
        ),
    )


def test_clinica_ativa_transcricao_com_chave_propria_sem_depender_do_env(ambiente_sem_global, monkeypatch):
    monkeypatch.setattr(ia, "config_da_clinica", lambda conn, cid: None)
    cid = uuid4()
    conn = ConnMemoria()

    # Inicialmente suspensa (sem chave global e sem chave da clínica)
    estado0 = transcricao.estado_publico(conn, cid)
    assert estado0["aceitar_audio"] is True
    assert estado0["ativa"] is False
    assert estado0["modo"] is None

    # Clínica salva chave própria da Groq
    transcricao.salvar_da_clinica(
        conn,
        cid,
        aceitar_audio=True,
        reaproveitar_ia=True,
        provedor="groq",
        modelo="whisper-large-v3-turbo",
        chave="gsk_chave_super_secreta_9876",
    )

    estado1 = transcricao.estado_publico(conn, cid)
    assert estado1["ativa"] is True
    assert estado1["origem"] == "clinica"
    assert estado1["modo"] == "chave_propria"
    assert estado1["provedor"] == "groq"
    assert estado1["chave_final"] == "9876"
    # A chave inteira nunca aparece no estado público nem em texto puro no JSON
    assert "gsk_chave_super_secreta_9876" not in str(estado1)
    assert "gsk_chave_super_secreta_9876" not in str(conn.settings)

    assert transcricao.ativa_na_clinica(conn, {"id": cid, "settings": conn.settings}) is True

    # Desligar aceitar_audio suspende imediatamente para a clínica, mantendo a chave guardada
    transcricao.salvar_da_clinica(conn, cid, aceitar_audio=False, reaproveitar_ia=True, provedor="groq", modelo="whisper-large-v3-turbo")
    assert transcricao.ativa_na_clinica(conn, {"id": cid, "settings": conn.settings}) is False
    estado2 = transcricao.estado_publico(conn, cid)
    assert estado2["ativa"] is False and estado2["tem_chave"] is True

    # Remover chave limpa os dados sensíveis
    transcricao.remover_chave(conn, cid)
    estado3 = transcricao.estado_publicica = transcricao.estado_publico(conn, cid)
    assert estado3["tem_chave"] is False and estado3["chave_final"] is None


def test_reaproveita_automaticamente_chave_openai_da_ia_da_clinica(ambiente_sem_global, monkeypatch):
    cid = uuid4()
    conn = ConnMemoria()
    monkeypatch.setattr(
        ia,
        "config_da_clinica",
        lambda c, id_: ia.ConfigIA("clinica", "openai", "gpt-4o-mini", "https://api.openai.com/v1", "responses", "sk-clinica-openai-1122"),
    )

    cfg = transcricao.config_da_clinica(conn, cid)
    assert cfg is not None
    assert (cfg.origem, cfg.modo, cfg.provedor, cfg.api_key) == ("clinica", "ia_openai", "openai", "sk-clinica-openai-1122")

    # Se a clínica desmarcar reaproveitar_ia sem cadastrar outra chave, desliga
    transcricao.salvar_da_clinica(conn, cid, aceitar_audio=True, reaproveitar_ia=False)
    assert transcricao.config_da_clinica(conn, cid) is None


def test_validacoes_de_provedor_e_url(ambiente_sem_global, monkeypatch):
    monkeypatch.setattr(ia, "config_da_clinica", lambda conn, cid: None)
    cid = uuid4()
    conn = ConnMemoria()

    with pytest.raises(ValueError, match="https://"):
        transcricao.salvar_da_clinica(conn, cid, aceitar_audio=True, provedor="outro", modelo="whisper-1", base_url="sem-http", chave="sk-123456789")

    with pytest.raises(ValueError, match="incompleta"):
        transcricao.salvar_da_clinica(conn, cid, aceitar_audio=True, provedor="openai", modelo="whisper-1", chave="curta")


def test_transcrever_com_chave_da_clinica_registra_origem_clinica_e_testar_wav(ambiente_sem_global, monkeypatch):
    monkeypatch.setattr(ia, "config_da_clinica", lambda conn, cid: None)
    cid, cvid = uuid4(), uuid4()
    conn = ConnMemoria()
    transcricao.salvar_da_clinica(
        conn,
        cid,
        aceitar_audio=True,
        provedor="openai",
        modelo="gpt-4o-mini-transcribe",
        chave="sk-propria-transcricao-4455",
    )

    chamadas: list[dict] = []

    class OpenAIFalso:
        def __init__(self, **kw):
            self.kw = kw
            self.audio = SimpleNamespace(
                transcriptions=SimpleNamespace(
                    create=lambda **c: chamadas.append({**kw, **c}) or SimpleNamespace(text=" bom dia, quero agendar ")
                )
            )

    monkeypatch.setattr(transcricao, "OpenAI", OpenAIFalso)

    # Testar conexão envia WAV válido de 0,25 s
    cfg_teste = transcricao.para_teste(conn, cid, "openai", "gpt-4o-mini-transcribe", None, None)
    assert cfg_teste is not None
    res_teste = transcricao.testar(cfg_teste)
    assert res_teste["ok"] is True
    assert chamadas[-1]["file"][1][:4] == b"RIFF"

    # Transcrever áudio real grava origem='clinica' e custo de US$ 0,003/min (60s -> 0.003)
    texto = transcricao.transcrever(conn, cid, cvid, b"OggS" * 500, "audio/ogg", 60)
    assert texto == "bom dia, quero agendar"
    assert len(conn.runs) == 1
    gravado = conn.runs[0]
    # (clinic_id, conversation_id, Jsonb([]), output, latency_ms, error, provider, model, origem, segundos, custo_usd)
    assert (gravado[6], gravado[7], gravado[8], gravado[9], float(gravado[10])) == (
        "openai",
        "gpt-4o-mini-transcribe",
        "clinica",
        60,
        0.003,
    )
