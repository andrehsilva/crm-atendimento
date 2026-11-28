"""Um serviço só: o backend entrega o painel compilado sem engolir as rotas da API."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.painel_web import servir_materiais, servir_painel


def _app(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>painel</html>", encoding="utf-8")
    (tmp_path / "assets" / "app-123.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "segredo.txt").write_text("não", encoding="utf-8")
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    assert servir_painel(app, tmp_path)
    return TestClient(app)


def test_rotas_do_painel_e_da_api(tmp_path):
    c = _app(tmp_path)
    assert c.get("/api/ping").json() == {"ok": True}
    r = c.get("/")
    assert "painel" in r.text and r.headers["cache-control"] == "no-cache"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert "painel" in c.get("/agenda").text  # rota da tela abre o index.html
    for rota in ("/api/nao-existe", "/webhooks/x"):
        r = c.get(rota)
        assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_nao_sai_da_pasta(tmp_path):
    c = _app(tmp_path)
    for caminho in ("/../segredo.txt", "/%2e%2e/segredo.txt", "/assets/../../segredo.txt"):
        assert "não" not in c.get(caminho).text


def test_sem_painel_compilado_fica_desligado(tmp_path):
    assert servir_painel(FastAPI(), tmp_path / "nao-existe") is False


def test_materiais_saem_como_html_e_nao_como_download(tmp_path, monkeypatch):
    (tmp_path / "apresentacao").write_text("<!doctype html><title>TemHorario · Apresentação</title>", encoding="utf-8")
    (tmp_path / "venda").write_text("<!doctype html><title>TemHorario · Material de venda</title>", encoding="utf-8")
    monkeypatch.setenv("PAINEL_DIST", str(tmp_path))
    app = FastAPI()
    assert servir_materiais(app) is True
    c = TestClient(app)
    for rota, titulo in (
        ("/apresentacao", "TemHorario · Apresentação"),
        ("/apresentacao/", "TemHorario · Apresentação"),
        ("/venda", "TemHorario · Material de venda"),
        ("/venda/", "TemHorario · Material de venda"),
        ("/vendas", "TemHorario · Material de venda"),
    ):
        r = c.get(rota)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert r.headers["content-disposition"] == "inline"
        assert titulo in r.text


def test_materiais_caem_para_docs_no_desenvolvimento(tmp_path, monkeypatch):
    # Sem o painel compilado (como no `npm run dev`), as páginas vêm de docs/divulgacao.
    monkeypatch.setenv("PAINEL_DIST", str(tmp_path / "nao-existe"))
    app = FastAPI()
    assert servir_materiais(app) is True
    r = TestClient(app).get("/apresentacao")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "TemHorario · Apresentação" in r.text
