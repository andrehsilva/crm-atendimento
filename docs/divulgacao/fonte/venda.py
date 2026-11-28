from comum import CSS, WEB, logo, whatsapp, agenda, kanban, link_whatsapp, dia_board

LAYOUT = """
/* ---------- específico do material de venda ---------- */
.features{display:grid;grid-template-columns:1fr 1fr;gap:0 clamp(32px,5vw,64px);border-top:1px solid var(--line);margin-top:clamp(36px,4vw,52px)}
.feature{display:grid;grid-template-columns:26px 1fr;gap:14px;padding:24px 0;border-bottom:1px solid var(--line)}
.feature .ic{font-size:19px;line-height:1.5}
.feature h3{font-size:18px;letter-spacing:-.02em;margin-bottom:6px}
.feature p{font-size:14.5px;line-height:1.6;color:var(--muted)}
.shots{display:grid;grid-template-columns:1fr 1fr;gap:clamp(24px,4vw,40px);margin-top:clamp(32px,4vw,48px);align-items:start}
.shots .janela{box-shadow:0 18px 44px rgba(31,26,33,.1)}
@media(max-width:900px){
.features{grid-template-columns:1fr}
.shots{grid-template-columns:1fr}
}
"""


def venda(contato):
    wpp = link_whatsapp(contato)
    return f"""<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TemHorario · Material de venda</title>
<meta name="description" content="Atendimento pelo WhatsApp e agenda da clínica em um só lugar. Conheça o TemHorario.">
<style>{CSS}{WEB}{LAYOUT}</style>
</head><body>

<header class="hero" id="top">
  <div class="wrap hero-bar">
    <a href="#top" aria-label="TemHorario">{logo(38, cor_texto="#fff")}</a>
    <span class="hero-tag">Para clínicas e consultórios</span>
    <a class="btn btn-primary btn-sm" href="{wpp}" target="_blank" rel="noopener">Falar com a gente</a>
  </div>
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <div class="hero-kicker"><span class="dot"></span> Atendimento e agenda em um só lugar</div>
      <h1 class="display">Atendimento pelo WhatsApp e agenda da clínica em um só lugar.</h1>
      <p class="lead">A Ísis conversa com seus clientes, oferece horários e cuida das marcações seguindo as regras que a sua clínica cadastrou. Sua equipe acompanha tudo pelo painel e assume a conversa quando precisar de uma pessoa.</p>
      <div class="hero-actions">
        <a class="btn btn-primary" href="{wpp}" target="_blank" rel="noopener">Quero uma demonstração</a>
        <a class="btn btn-ghost" href="#recursos">Ver o que ele faz</a>
      </div>
      <p class="hero-note">Feito para odontologia, medicina, fisioterapia, psicologia e outros consultórios com horário marcado.</p>
    </div>
    <div class="hero-visual">{whatsapp()}</div>
  </div>
  <div class="hero-day">{dia_board()}</div>
</header>

<section class="section sand">
  <div class="wrap split">
    <div>
      <h2 class="h2">O WhatsApp virou a porta de entrada. E a agenda ficou espalhada.</h2>
    </div>
    <ul class="checklist">
      <li>Mensagens chegando o dia todo, muitas fora do horário.</li>
      <li>Agenda no caderno ou planilha, e o WhatsApp em outro lugar.</li>
      <li>Tempo gasto confirmando consulta, uma por uma.</li>
      <li>Paciente que some depois do primeiro “oi”.</li>
      <li>Ninguém sabe ao certo quem já foi atendido e quem está esperando.</li>
    </ul>
  </div>
</section>

<section class="section" id="recursos">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Menos tarefa repetida. Mais tempo para cuidar.</h2>
    </div>
    <div class="features">
      <div class="feature"><div class="ic">💬</div><div><h3>Atendimento no WhatsApp</h3><p>Entende mensagens picadas e áudios, responde sobre a clínica e conduz a marcação.</p></div></div>
      <div class="feature"><div class="ic">📅</div><div><h3>Agenda que não deixa conflitar</h3><p>Horário de funcionamento, pausas e agenda de cada profissional são conferidos pelo sistema, não pela memória da IA.</p></div></div>
      <div class="feature"><div class="ic">🔔</div><div><h3>Confirmação e lembrete</h3><p>Lembrete na véspera: o cliente responde 1 para confirmar, 2 para remarcar ou 3 para cancelar, e a agenda já se atualiza.</p></div></div>
      <div class="feature"><div class="ic">🙋</div><div><h3>Equipe no controle</h3><p>A recepção assume qualquer conversa, marca e cancela pelo painel. A Ísis pede ajuda quando precisa.</p></div></div>
      <div class="feature"><div class="ic">📊</div><div><h3>CRM e clientes</h3><p>Cada contato no seu momento: novo, agendado, confirmado, cancelado. Observações e histórico de cada cliente.</p></div></div>
      <div class="feature"><div class="ic">🔁</div><div><h3>Tratamentos e retornos</h3><p>Sessões em série, horário fixo semanal, pós-consulta e convite de retorno na data certa.</p></div></div>
      <div class="feature"><div class="ic">🎂</div><div><h3>Aniversário e campanhas</h3><p>Mensagens agendadas (Natal, férias, avisos) enviadas com intervalo, sem disparar tudo de uma vez.</p></div></div>
      <div class="feature"><div class="ic">📱</div><div><h3>No celular também</h3><p>Agenda do dia, CRM, mensagens e clientes num painel simples para o celular.</p></div></div>
    </div>
  </div>
</section>

<section class="section sand">
  <div class="wrap">
    <div class="split-head">
      <div>
        <h2 class="h2">Agenda e CRM no mesmo lugar.</h2>
      </div>
      <p class="lead">A equipe vê o dia, a semana e cada contato sem abrir outra ferramenta. A recepção assume quando quiser.</p>
    </div>
    <div class="shots">
      <div>{agenda(lado=False)}<p class="caption">Agenda da semana. Ilustração com dados fictícios.</p></div>
      <div>{kanban(lado=False)}<p class="caption">CRM. Ilustração com dados fictícios.</p></div>
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Feito para quem trabalha com horário marcado.</h2>
    </div>
    <div class="chips">
      <span>Odontologia</span><span>Medicina</span><span>Fisioterapia</span><span>Psicologia</span>
      <span>Psicanálise</span><span>Psiquiatria</span><span>Estética</span><span>Outros consultórios</span>
    </div>
  </div>
</section>

<section class="section dark" id="contato">
  <div class="wrap cta-grid">
    <div>
      <h2 class="h2">Veja a Ísis atendendo na prática.</h2>
      <p class="lead">Agende uma demonstração de 20 minutos: mostramos o WhatsApp, a agenda e o painel com os horários e procedimentos da sua clínica.</p>
    </div>
    <div class="contact-card">
      {logo(40, cor_texto="#fff")}
      <div class="label">Fale com a gente</div>
      <div class="value">{contato}</div>
      <a class="btn btn-primary" href="{wpp}" target="_blank" rel="noopener">Chamar no WhatsApp</a>
    </div>
  </div>
</section>

<footer class="footer">
  <div class="wrap">
    <a href="#top" aria-label="TemHorario">{logo(26, cor_texto="#fff")}</a>
    <small>Conexão com o WhatsApp por integração não oficial (WAHA). Imagens ilustrativas com dados fictícios.</small>
  </div>
</footer>

</body></html>"""
