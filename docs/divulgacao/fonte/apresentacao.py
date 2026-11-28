from comum import CSS, WEB, logo, whatsapp, lembrete, agenda, kanban, celular_painel, link_whatsapp, dia_board

LAYOUT = """
/* ---------- específico da apresentação ---------- */
.steps{display:grid;grid-template-columns:repeat(3,1fr);border-top:1px solid var(--line);margin-top:clamp(40px,5vw,60px)}
.step{padding:30px 30px 0 0;border-right:1px solid var(--line)}
.step:not(:first-child){padding-left:30px}
.step:last-child{border-right:0}
.step-n{display:block;font-size:clamp(40px,4.6vw,58px);font-weight:700;line-height:1;letter-spacing:-.05em;color:var(--marca);margin-bottom:20px}
.step h3{font-size:20px;margin-bottom:10px}
.step p{font-size:15.5px;line-height:1.65;color:var(--muted)}
.four{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid var(--line);margin-top:clamp(36px,4vw,52px)}
.rel{padding:28px 26px 0 0;border-right:1px solid var(--line)}
.rel:not(:first-child){padding-left:26px}
.rel:last-child{border-right:0}
.rel .ic{font-size:22px;margin-bottom:14px;line-height:1}
.rel h3{font-size:18px;margin-bottom:8px}
.rel p{font-size:14.5px;line-height:1.6;color:var(--muted)}
@media(max-width:900px){
.steps{grid-template-columns:1fr;border-top:0}
.step{padding:26px 0;border-right:0;border-top:1px solid var(--line)}
.step:not(:first-child){padding-left:0}
.four{grid-template-columns:1fr 1fr;border-top:0}
.rel{padding:26px 0;border-right:0;border-top:1px solid var(--line)}
.rel:not(:first-child){padding-left:0}
}
@media(max-width:560px){
.four{grid-template-columns:1fr}
}
"""


def apresentacao(contato):
    wpp = link_whatsapp(contato)
    return f"""<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TemHorario · Apresentação</title>
<meta name="description" content="Atendimento pelo WhatsApp e agenda da clínica em um só lugar. Conheça a Ísis, a assistente virtual do TemHorario.">
<style>{CSS}{WEB}{LAYOUT}</style>
</head><body>

<header class="hero" id="top">
  <div class="wrap hero-bar">
    <a href="#top" aria-label="TemHorario">{logo(38, cor_texto="#fff")}</a>
    <nav class="hero-nav" aria-label="Seções">
      <a href="#problema">O problema</a>
      <a href="#solucao">A Ísis</a>
      <a href="#como-funciona">Como funciona</a>
      <a href="#agenda">Agenda</a>
    </nav>
    <a class="btn btn-primary btn-sm" href="{wpp}" target="_blank" rel="noopener">Falar com a gente</a>
  </div>
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <div class="hero-kicker"><span class="dot"></span> Atendimento e agenda para clínicas</div>
      <h1 class="display">Atendimento pelo WhatsApp e agenda da clínica em um só lugar.</h1>
      <p class="lead">A Ísis responde, marca, remarca e lembra. Sua equipe acompanha tudo pelo painel — sem perder uma mensagem.</p>
      <div class="hero-actions">
        <a class="btn btn-primary" href="{wpp}" target="_blank" rel="noopener">Quero uma demonstração</a>
        <a class="btn btn-ghost" href="#como-funciona">Ver como funciona</a>
      </div>
      <p class="hero-note">Feito para odontologia, medicina, fisioterapia, psicologia e outros consultórios com horário marcado.</p>
    </div>
    <div class="hero-visual">{whatsapp()}</div>
  </div>
  <div class="hero-day">{dia_board()}</div>
</header>

<section class="section sand" id="problema">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">A agenda da clínica começa no WhatsApp. E é aí que a recepção se perde.</h2>
    </div>
    <div class="problems">
      <article class="problem">
        <div class="ic">💬</div>
        <h3>Mensagens o dia todo</h3>
        <p>“Oi”, “tem horário?”, “quanto custa?” — muitas chegam com a recepção ocupada ou fora do expediente.</p>
      </article>
      <article class="problem">
        <div class="ic">🗂️</div>
        <h3>Informação espalhada</h3>
        <p>WhatsApp num lugar, agenda em outro, planilha em outro. Fica difícil saber quem está esperando resposta.</p>
      </article>
      <article class="problem">
        <div class="ic">⏱️</div>
        <h3>Tempo em tarefas repetidas</h3>
        <p>Confirmar consulta por consulta, remarcar, lembrar do retorno. A equipe faz tudo à mão.</p>
      </article>
    </div>
  </div>
</section>

<section class="section" id="solucao">
  <div class="wrap split wide">
    <div>
      <h2 class="h2">A Ísis atende no WhatsApp. Sua equipe acompanha pelo painel.</h2>
      <p class="lead">Ela conversa com o cliente, consulta a agenda e só oferece o que cabe nas regras da clínica. Quando o caso pede uma pessoa, passa para a recepção.</p>
      <ul class="checklist">
        <li><b>Responde</b> sobre a clínica com as informações que vocês cadastraram.</li>
        <li><b>Oferece horários livres</b> e marca, remarca ou cancela.</li>
        <li><b>Entende</b> mensagens picadas e áudios.</li>
        <li><b>Passa para a recepção</b> quando o caso pede uma pessoa.</li>
      </ul>
    </div>
    <div class="visual">{whatsapp()}</div>
  </div>
</section>

<section class="section sand" id="como-funciona">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Três passos, do cadastro ao atendimento.</h2>
    </div>
    <div class="steps">
      <div class="step"><span class="step-n">1</span><h3>A clínica configura</h3>
        <p>Horários, pausas, profissionais e a agenda de cada um, procedimentos, convênios e o jeito de falar com os clientes.</p></div>
      <div class="step"><span class="step-n">2</span><h3>A Ísis conversa</h3>
        <p>No WhatsApp da clínica, ela atende, oferece horários e cuida das marcações seguindo essas regras.</p></div>
      <div class="step"><span class="step-n">3</span><h3>A equipe acompanha</h3>
        <p>Conversas, agenda e contatos aparecem em tempo real no painel. A recepção assume quando quiser.</p></div>
    </div>
    <p class="note">A segurança da agenda fica no sistema: conflito de horário, expediente e agenda do profissional são conferidos pelo código — a Ísis só pede, o sistema decide.</p>
  </div>
</section>

<section class="section" id="agenda">
  <div class="wrap">
    <div class="split-head">
      <div>
        <h2 class="h2">Uma agenda que não deixa marcar errado.</h2>
      </div>
      <ul class="checklist">
        <li>Visão por dia ou semana, por profissional.</li>
        <li>Arraste uma sessão para remarcar.</li>
        <li>Séries de sessões e horário fixo semanal para tratamentos.</li>
        <li>Status claros: aguardando, confirmada, compareceu, faltou.</li>
      </ul>
    </div>
    <div class="wide-shot">{agenda()}<p class="caption">Ilustração com dados fictícios.</p></div>
  </div>
</section>

<section class="section dark" id="lembrete">
  <div class="wrap split wide">
    <div>
      <h2 class="h2">O cliente confirma respondendo um número.</h2>
      <p class="lead">Na véspera, a Ísis manda um lembrete simples. A resposta atualiza a agenda e o CRM na hora.</p>
      <ul class="checklist">
        <li>Aviso na hora ao marcar, remarcar ou cancelar.</li>
        <li>Lembrete na véspera: 1 Confirmar · 2 Remarcar · 3 Cancelar.</li>
        <li>A resposta já atualiza a agenda e o CRM.</li>
        <li>Resumo do dia no WhatsApp do profissional, de manhã.</li>
      </ul>
    </div>
    <div class="visual">{lembrete()}</div>
  </div>
</section>

<section class="section" id="crm">
  <div class="wrap">
    <div class="split-head">
      <div>
        <h2 class="h2">Cada contato no seu momento.</h2>
      </div>
      <ul class="checklist">
        <li>Novo contato, agendado, confirmado, cancelado.</li>
        <li>Atendimento automático ou manual em cada conversa.</li>
        <li>Alerta de contato parado há mais de 24 horas.</li>
        <li>Observações e histórico de cada cliente.</li>
      </ul>
    </div>
    <div class="wide-shot">{kanban()}<p class="caption">Ilustração com dados fictícios.</p></div>
  </div>
</section>

<section class="section sand" id="relacionamento">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Depois da consulta, a clínica continua presente.</h2>
    </div>
    <div class="four">
      <div class="rel"><div class="ic">🩺</div><h3>Pós-consulta</h3><p>Mensagem de cuidado depois do atendimento.</p></div>
      <div class="rel"><div class="ic">🔁</div><h3>Retorno</h3><p>Convite para voltar na data combinada.</p></div>
      <div class="rel"><div class="ic">🎂</div><h3>Aniversário</h3><p>Mensagem automática no dia, com o nome do cliente.</p></div>
      <div class="rel"><div class="ic">📣</div><h3>Campanhas</h3><p>Natal, férias, avisos — com envio espaçado.</p></div>
    </div>
  </div>
</section>

<section class="section" id="celular">
  <div class="wrap split wide">
    <div>
      <h2 class="h2">O dia da clínica no celular.</h2>
      <ul class="checklist">
        <li>Agenda do dia, com setas para os próximos dias.</li>
        <li>CRM simples: nome e status de quem falou hoje.</li>
        <li>Mensagens e clientes, com comentário rápido.</li>
        <li>Configurações e relatórios ficam no computador.</li>
      </ul>
    </div>
    <div class="visual">{celular_painel()}</div>
  </div>
</section>

<section class="section sand" id="gestao">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Informação para decidir, sem planilha manual.</h2>
    </div>
    <div class="problems">
      <article class="problem">
        <div class="ic">📥</div>
        <h3>Relatórios em Excel</h3>
        <p>Atendimentos, produção por profissional, faltas e cancelamentos, aniversariantes e pacientes para chamar de volta.</p>
      </article>
      <article class="problem">
        <div class="ic">❓</div>
        <h3>Pergunte à assistente</h3>
        <p>A equipe pergunta “quantos pacientes vieram este mês?” e recebe a resposta — só leitura, só dados da clínica.</p>
      </article>
      <article class="problem">
        <div class="ic">🎨</div>
        <h3>Do jeito da clínica</h3>
        <p>Logo, cores, termos do segmento (consulta, sessão, atendimento) e o tom de voz da Ísis.</p>
      </article>
    </div>
  </div>
</section>

<section class="section" id="segmentos">
  <div class="wrap">
    <div class="section-head">
      <h2 class="h2">Feito para quem trabalha com horário marcado.</h2>
    </div>
    <div class="chips">
      <span>Odontologia</span><span>Medicina</span><span>Fisioterapia</span><span>Psicologia</span>
      <span>Psicanálise</span><span>Psiquiatria</span><span>Estética</span><span>Outros consultórios</span>
    </div>
    <p class="note">Cada segmento já vem com termos, procedimentos iniciais e orientações próprios. Convênios, vários profissionais e horários diferentes por profissional são suportados.</p>
  </div>
</section>

<section class="section dark" id="contato">
  <div class="wrap cta-grid">
    <div>
      <h2 class="h2">Vamos ver a Ísis atendendo a sua clínica?</h2>
      <p class="lead">Uma demonstração de 20 minutos com os seus horários e procedimentos.</p>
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
    <small>Atendimento e agenda para clínicas. Imagens ilustrativas com dados fictícios.</small>
  </div>
</footer>

</body></html>"""
