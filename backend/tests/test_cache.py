"""Etapa 32 (desempenho): cache curto do que é pedido em toda tela — e que nunca mostra dado velho depois de gravar."""

from app import tratamentos, uso_ia
from app.api.painel import _pendencias_de
from app.core import cache
from app.main import _invalidar_cache_da_rota
from tests.test_acesso import _como, _usuario, cliente  # noqa: F401 — fixture reaproveitada


def test_memo_guarda_e_limpar_apaga():
    cache.ATIVO = True
    chamadas = []
    calc = lambda: chamadas.append(1) or len(chamadas)  # noqa: E731
    assert cache.memo("x", 30, calc) == 1 and cache.memo("x", 30, calc) == 1  # 2ª vez veio do cache
    cache.limpar()
    assert cache.memo("x", 30, calc) == 2
    assert cache.memo("y", -1, calc) == 3 and cache.memo("y", -1, calc) == 4  # vencido: calcula de novo


def test_invalidar_direcionado_por_rota():
    cache.ATIVO = True
    cache.limpar()
    cid = "11111111-1111-1111-1111-111111111111"
    outra = "22222222-2222-2222-2222-222222222222"
    cache.guardar("usuario:u1", 300, "U1")
    cache.guardar(f"clinica:{cid}", 300, "C1")
    cache.guardar(f"clinica_base:{cid}", 300, "CB1")
    cache.guardar(f"cadastros:{cid}", 300, "CAD1")
    cache.guardar(f"clinica:{outra}", 300, "C2")
    cache.guardar("clinicas:u1", 300, ["C1"])

    # escrita operacional (agenda, pacientes, notificações, conversa) não apaga cache de usuário/clínica
    for rota in (
        f"/api/clinics/{cid}/notificacoes/lidas",
        f"/api/clinics/{cid}/appointments",
        f"/api/clinics/{cid}/patients/abc/stage",
        f"/api/clinics/{cid}/conversations/xyz/reply",
    ):
        _invalidar_cache_da_rota(rota)
    assert cache.obter("usuario:u1") == "U1"
    assert cache.obter(f"clinica:{cid}") == "C1"
    assert cache.obter(f"cadastros:{cid}") == "CAD1"

    # escrita em config/canal da clínica apaga só a clínica afetada (mantém usuário e outra clínica)
    _invalidar_cache_da_rota(f"/api/clinics/{cid}/whatsapp/reiniciar")
    assert cache.obter("usuario:u1") == "U1"
    assert cache.obter(f"clinica:{outra}") == "C2"
    assert cache.obter(f"clinica:{cid}") is cache._VAZIO
    assert cache.obter(f"clinica_base:{cid}") is cache._VAZIO
    assert cache.obter(f"cadastros:{cid}") is cache._VAZIO
    assert cache.obter("clinicas:u1") is cache._VAZIO

    # escrita em admin/auth limpa tudo
    _invalidar_cache_da_rota("/api/admin/clinics")
    assert cache.obter("usuario:u1") is cache._VAZIO
    assert cache.obter(f"clinica:{outra}") is cache._VAZIO


def test_helpers_consolidados_tags_pendencias_e_uso_ia():
    assert tratamentos.montar_tags(0, [], "particular", None) == [
        {"codigo": "novo", "rotulo": "Novo"},
        {"codigo": "particular", "rotulo": "Particular"},
    ]
    assert tratamentos.montar_tags(
        3, [{"status": "aguardando", "procedimento": "Implante", "motivo_espera": "exame", "motivo_texto": None}],
        "convenio", "Uniodonto",
    ) == [
        {"codigo": "recorrente", "rotulo": "Recorrente"},
        {"codigo": "aguardando", "rotulo": "Aguardando exame", "procedimento": "Implante"},
        {"codigo": "convenio", "rotulo": "Uniodonto"},
    ]
    assert uso_ia.montar_situacao(8, 10) == {"gasto_usd": 8.0, "teto_usd": 10.0, "pct": 80.0, "nivel": "aviso"}
    assert uso_ia.montar_situacao(10, 10)["nivel"] == "pausada"
    assert _pendencias_de(
        {"name": "Clínica A", "address": "Rua 1", "settings": {"telefone_urgencia": "192", "segmento": "odonto",
         "nome_assistente": "Ísis", "tratamento": "você", "cor": "#b85c74"}, "tem_horarios": True, "tem_equipe": True,
         "ia_verificada": True}, ia_ativa=True, ia_propria=False,
    ) == []


def test_gravar_limpa_o_cache_dos_dados_da_clinica(cliente, conn, clinica):  # noqa: F811
    cache.ATIVO = True
    adm = _como(cliente, _usuario(conn, clinic_id=clinica.id, papel="clinic_admin"))
    assert adm.get(f"/api/clinics/{clinica.id}").json()["name"] == "Clínica Teste A"
    conn.execute("update clinics set name = 'Mudou por fora' where id = %s", (clinica.id,))
    assert adm.get(f"/api/clinics/{clinica.id}").json()["name"] == "Clínica Teste A"  # ainda do cache (até 30 s)
    adm.post(f"/api/clinics/{clinica.id}/whatsapp/reiniciar")  # qualquer gravação (mesmo recusada) limpa
    assert adm.get(f"/api/clinics/{clinica.id}").json()["name"] == "Mudou por fora"


def test_cadastros_vem_do_cache_ate_gravar(cliente, conn, clinica):  # noqa: F811
    cache.ATIVO = True
    adm = _como(cliente, _usuario(conn, clinic_id=clinica.id, papel="clinic_admin"))
    antes = len(adm.get(f"/api/clinics/{clinica.id}/cadastros").json()["profissionais"])
    conn.execute("insert into professionals (clinic_id, name) values (%s, 'Dr. Novo')", (clinica.id,))
    assert len(adm.get(f"/api/clinics/{clinica.id}/cadastros").json()["profissionais"]) == antes
    cache.limpar()
    assert len(adm.get(f"/api/clinics/{clinica.id}/cadastros").json()["profissionais"]) == antes + 1
