"""Issue #8 — renderização e estrutura dos 3 modelos do site promocional (Elegante, Moderno e Acolhedor)."""

import pytest

from app.site import montagem

SOBRE_REAL = """A Clínica Rodrigues é um espaço dedicado à saúde bucal e estética do sorriso.

Informações práticas:
- Especialidades: Clínica geral, prevenção (limpeza), restaurações e estética.
- Convênios e pagamentos: Pix, cartão de débito e parcelamento no crédito.
- Chegada: Recomendamos chegar com 10 minutos de antecedência."""


def _dados_exemplo(*, com_foto: bool = True, equipe_no_topo: bool = True, ordem: list[str] | None = None) -> dict:
    equipe = [
        {
            "nome": "Dra. Ana Lima",
            "primeiro_nome": "Dra. Ana",
            "iniciais": "AL",
            "especialidade": "Clínica geral e estética",
            "bio": "Atendimento cuidadoso com hora marcada.",
            "foto_url": "/site/rodrigues/equipe/1/foto?v=1" if com_foto else None,
        },
        {
            "nome": "Dr. Bruno Costa",
            "primeiro_nome": "Dr. Bruno",
            "iniciais": "BC",
            "especialidade": "Implantodontia",
            "bio": "Reabilitação oral e implantes.",
            "foto_url": None,
        },
    ]
    carrossel = sorted(equipe, key=lambda p: p["foto_url"] is None) if equipe_no_topo else []
    horarios = [
        {"dia": d, "curto": d[:3], "faixas": "08:00–12:00 · 13:00–18:00" if i < 5 else None,
         "lista": ["08:00–12:00", "13:00–18:00"] if i < 5 else []}
        for i, d in enumerate(montagem.DIAS)
    ]
    ordem_final = ordem if ordem is not None else ["sobre", "procedimentos", "galeria", "visita"]
    rotulos_nav = {"sobre": "Sobre", "procedimentos": "Procedimentos", "galeria": "Espaço", "visita": "Localização"}
    return {
        "nome": "Clínica Rodrigues",
        "slug": "rodrigues",
        "endereco": "Rua das Flores, 123 — Centro, São Paulo/SP",
        "cidade": "São Paulo",
        "titulo": "Clínica Rodrigues",
        "frase_propria": None,
        "frase": "Uma clínica odontológica em São Paulo. Consultas com hora marcada.",
        "sobre": SOBRE_REAL,
        "sobre_estruturado": montagem.estruturar_sobre(SOBRE_REAL),
        "galeria": [{"url": "/site/rodrigues/galeria/f1", "legenda": "Recepção iluminada"}],
        "secoes": {"ordem": ordem_final, "ocultas": [], "equipe_no_topo": equipe_no_topo, "procedimentos_ocultos": []},
        "segmento": "Odontologia",
        "tipo_negocio": "uma clínica odontológica",
        "termos": {"atendimento": "consulta", "atendimentos": "consultas", "genero": "f"},
        "assistente": "Ísis",
        "chamada": "Agende sua consulta pelo WhatsApp.",
        "tons": montagem.tons("#1f6feb"),
        "logo_url": "/site/rodrigues/logo?v=1",
        "favicon_url": "/site/rodrigues/logo?v=1",
        "iniciais": "C",
        "telefone": "(16) 99112-2235",
        "whatsapp_url": "https://wa.me/5516991122235?text=Ol%C3%A1",
        "mapa_url": "https://maps.app.goo.gl/rodrigues",
        "orientacao_visita": "Chegue 10 min antes e traga documento com foto.",
        "horarios": horarios,
        "horarios_agrupados": montagem.agrupar_horarios(horarios),
        "texto_zap": "Olá! Vim pelo site da Clínica Rodrigues e gostaria de agendar uma consulta.",
        "procedimentos": [
            {
                "nome": "Limpeza e profilaxia",
                "descricao": "Prevenção completa e remoção de tártaro.",
                "duracao": "45 min",
                "preco": "R$ 180,00",
                "whatsapp_url": "https://wa.me/5516991122235?text=Agendar%20Limpeza",
            }
        ],
        "equipe": equipe,
        "carrossel": carrossel,
        "tem_foto_topo": any(p["foto_url"] for p in carrossel),
        "destaque": equipe[0] if equipe_no_topo else None,
        "apresentacao": SOBRE_REAL,
        "ordem": ordem_final,
        "nav": [{"id": f"sec-{x}", "rotulo": rotulos_nav[x]} for x in ordem_final],
        "hoje": 1,
        "painel_url": "https://temhorario.sacadaweb.com.br",
        "url": "https://temhorario.sacadaweb.com.br/site/rodrigues",
        "imagem_url": "https://temhorario.sacadaweb.com.br/site/rodrigues/logo?v=1",
        "plataforma": "Ísis",
        "schema_tipo": "Dentist",
    }


def test_estruturar_sobre_separa_destaque_subtitulo_e_topicos():
    est = montagem.estruturar_sobre(SOBRE_REAL)
    assert est["destaque"].startswith("A Clínica Rodrigues é um espaço")
    assert est["blocos"][0] == {"tipo": "subtitulo", "texto": "Informações práticas"}
    lista = est["blocos"][1]
    assert lista["tipo"] == "lista"
    assert lista["itens"][0]["rotulo"] == "Especialidades"
    assert "prevenção" in lista["itens"][0]["texto"]


@pytest.mark.parametrize("layout", ["classico", "moderno", "acolhedor"])
def test_tres_modelos_renderizam_com_foto_topicos_maps_e_link_por_procedimento(layout):
    d = _dados_exemplo(com_foto=True)
    html = montagem._env.get_template(f"{layout}.html").render(s=d, json_ld=montagem._json_ld(d), previa=False)
    assert "Clínica Rodrigues" in html
    assert "Dra. Ana Lima" in html or "Dra. Ana" in html
    assert "Limpeza e profilaxia" in html
    assert "R$ 180,00" in html
    # Link direto de agendamento do procedimento específico
    assert "https://wa.me/5516991122235?text=Agendar%20Limpeza" in html
    # Integração com Google Maps próprio e orientação de 1ª visita
    assert "https://maps.app.goo.gl/rodrigues" in html
    assert "Chegue 10 min antes e traga documento com foto." in html
    # Sobre estruturado com subtítulo e rótulos destacados
    assert "Informações práticas" in html
    assert "<strong>Especialidades</strong>" in html
    # Nenhum script inline além do JSON-LD e do carrossel externo
    limpo = html.replace('<script type="application/ld+json">', "").replace('<script src="/site/_estatico/js/carrossel.js" defer></script>', "")
    assert "<script" not in limpo


def test_elegante_sem_foto_mostra_vitrine_editorial_sem_bloco_vazio():
    d = _dados_exemplo(com_foto=False)
    html = montagem._env.get_template("classico.html").render(s=d, json_ld=montagem._json_ld(d), previa=True)
    assert 'class="vitrine"' in html
    assert "Atendimento com hora marcada" in html
    assert "Dra. Ana Lima" in html
    assert "Prévia: só a equipe da clínica vê esta página." in html


def test_acolhedor_respeita_equipe_fora_do_topo_e_ordem_das_secoes():
    d = _dados_exemplo(com_foto=True, equipe_no_topo=False, ordem=["visita", "sobre"])
    html = montagem._env.get_template("acolhedor.html").render(s=d, json_ld=montagem._json_ld(d), previa=False)
    assert "data-carrossel" not in html and "Eu sou" not in html
    assert "Como podemos ajudar" not in html
    corpo = html[html.index("<body>"):]
    assert corpo.index("Quando atendemos") < corpo.index("A Clínica Rodrigues é um espaço")


def test_escape_contra_xss_nos_tres_modelos():
    d = _dados_exemplo()
    d["titulo"] = '<script>alert("xss")</script>'
    for layout in ("classico", "moderno", "acolhedor"):
        html = montagem._env.get_template(f"{layout}.html").render(s=d, json_ld=montagem._json_ld(d), previa=False)
        assert '<script>alert("xss")</script>' not in html
        assert "&lt;script&gt;" in html


def test_moderno_com_um_profissional_nao_usa_trilho_nem_sombra_interna_na_foto():
    d = _dados_exemplo(com_foto=True)
    d["equipe"] = d["equipe"][:1]
    d["carrossel"] = d["equipe"][:1]
    html = montagem._env.get_template("moderno.html").render(s=d, json_ld=montagem._json_ld(d), previa=False)
    assert "vitrine-foto" in html
    assert "rodape-foto" in html
    assert "data-trilho" not in html  # 1 profissional só: sem scroll container que corte cantos/sombras

