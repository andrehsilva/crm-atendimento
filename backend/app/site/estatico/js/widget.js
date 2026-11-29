// Widget público de agendamento no site da clínica (Issue #11). Sem dependências externas; 100% compatível com CSP 'self'.
(function () {
  const raiz = document.querySelector('[data-widget-agendamento]')
  if (!raiz) return

  const endpoint = raiz.getAttribute('data-endpoint') || ''
  const slug = raiz.getAttribute('data-slug') || 'clinica'
  const assistente = raiz.getAttribute('data-assistente') || 'Assistente'
  const chaveStorage = 'isis_widget_' + slug

  const janela = raiz.querySelector('[data-wgt-janela]')
  const btnAbrir = raiz.querySelector('[data-wgt-abrir]')
  const btnFechar = raiz.querySelector('[data-wgt-fechar]')
  const formIdent = raiz.querySelector('[data-wgt-form]')
  const inputNome = formIdent.querySelector('input[name="nome"]')
  const inputTel = formIdent.querySelector('input[name="telefone"]')
  const caixaErro = raiz.querySelector('[data-wgt-erro]')
  const btnEntrar = raiz.querySelector('[data-wgt-entrar]')

  const telaConversa = raiz.querySelector('[data-wgt-conversa]')
  const resumoPaciente = raiz.querySelector('[data-wgt-resumo-paciente]')
  const btnReiniciar = raiz.querySelector('[data-wgt-reiniciar]')
  const listaMsgs = raiz.querySelector('[data-wgt-mensagens]')
  const digitando = raiz.querySelector('[data-wgt-digitando]')
  const sugestoes = raiz.querySelector('[data-wgt-sugestoes]')
  const formEnvio = raiz.querySelector('[data-wgt-envio]')
  const inputTexto = raiz.querySelector('[data-wgt-texto]')
  const btnEnviar = raiz.querySelector('[data-wgt-btn-enviar]')

  let sessao = null
  let enviando = false
  let timerPoll = null

  function formatarTelefone(v) {
    const d = v.replace(/\D/g, '').slice(0, 11)
    if (d.length <= 2) return d.length ? '(' + d : ''
    if (d.length <= 6) return '(' + d.slice(0, 2) + ') ' + d.slice(2)
    if (d.length <= 10) return '(' + d.slice(0, 2) + ') ' + d.slice(2, 6) + '-' + d.slice(6)
    return '(' + d.slice(0, 2) + ') ' + d.slice(2, 7) + '-' + d.slice(7)
  }

  inputTel.addEventListener('input', () => {
    inputTel.value = formatarTelefone(inputTel.value)
  })

  function mostrarErro(msg) {
    if (!msg) {
      caixaErro.hidden = true
      caixaErro.textContent = ''
      return
    }
    caixaErro.textContent = msg
    caixaErro.hidden = false
  }

  function salvarSessao(dados) {
    sessao = dados
    try {
      sessionStorage.setItem(chaveStorage, JSON.stringify(dados))
    } catch (_) {}
  }

  function limparSessao() {
    sessao = null
    try {
      sessionStorage.removeItem(chaveStorage)
    } catch (_) {}
    pararPoll()
    formIdent.hidden = false
    telaConversa.hidden = true
    listaMsgs.textContent = ''
    sugestoes.hidden = false
  }

  function rolarParaFim() {
    listaMsgs.scrollTop = listaMsgs.scrollHeight
  }

  function desenharMensagens(mensagens) {
    listaMsgs.textContent = ''
    const boasVindas = document.createElement('div')
    boasVindas.className = 'wgt-bolha wgt-bolha-out'
    const autorBv = document.createElement('span')
    autorBv.className = 'wgt-autor'
    autorBv.textContent = assistente
    boasVindas.appendChild(autorBv)
    boasVindas.appendChild(
      document.createTextNode(
        'Olá, ' + (sessao?.primeiro_nome || '') + '! Como posso ajudar no seu agendamento hoje?'
      )
    )
    listaMsgs.appendChild(boasVindas)

    for (const m of mensagens || []) {
      const div = document.createElement('div')
      const dePaciente = m.direction === 'in'
      div.className = 'wgt-bolha ' + (dePaciente ? 'wgt-bolha-in' : 'wgt-bolha-out')
      if (!dePaciente) {
        const rot = document.createElement('span')
        rot.className = 'wgt-autor'
        rot.textContent = m.author === 'recepcao' ? 'Equipe da clínica' : assistente
        div.appendChild(rot)
      }
      div.appendChild(document.createTextNode(m.content || ''))
      listaMsgs.appendChild(div)
    }
    if (mensagens && mensagens.length > 0) {
      sugestoes.hidden = true
    }
    rolarParaFim()
  }

  function abrirTelaConversa(mensagens) {
    formIdent.hidden = true
    telaConversa.hidden = false
    resumoPaciente.textContent = sessao.nome + ' · ' + sessao.telefone
    desenharMensagens(mensagens || [])
    iniciarPoll()
    if (!janela.hidden) inputTexto.focus()
  }

  async function atualizarMensagens() {
    if (!sessao || enviando || janela.hidden) return
    try {
      const r = await fetch(endpoint + '/mensagens?token=' + encodeURIComponent(sessao.token), {
        credentials: 'same-origin',
      })
      if (r.status === 401) {
        limparSessao()
        return
      }
      if (!r.ok) return
      const d = await r.json()
      desenharMensagens(d.mensagens || [])
    } catch (_) {}
  }

  function iniciarPoll() {
    if (!timerPoll) timerPoll = setInterval(atualizarMensagens, 5000)
  }

  function pararPoll() {
    if (timerPoll) {
      clearInterval(timerPoll)
      timerPoll = null
    }
  }

  function alternarJanela(abrir) {
    const vaiAbrir = typeof abrir === 'boolean' ? abrir : janela.hidden
    janela.hidden = !vaiAbrir
    btnAbrir.setAttribute('aria-expanded', vaiAbrir ? 'true' : 'false')
    if (vaiAbrir) {
      if (sessao) {
        atualizarMensagens()
        iniciarPoll()
        inputTexto.focus()
      } else {
        inputNome.focus()
      }
    } else {
      pararPoll()
    }
  }

  btnAbrir.addEventListener('click', () => alternarJanela())
  btnFechar.addEventListener('click', () => alternarJanela(false))
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !janela.hidden) alternarJanela(false)
  })
  btnReiniciar.addEventListener('click', () => {
    limparSessao()
    inputNome.focus()
  })

  formIdent.addEventListener('submit', async (e) => {
    e.preventDefault()
    mostrarErro('')
    const nome = inputNome.value.trim()
    const telefone = inputTel.value.trim()
    if (nome.split(/\s+/).filter((p) => p.length >= 2).length < 2) {
      mostrarErro('Informe seu nome e sobrenome.')
      inputNome.focus()
      return
    }
    if (telefone.replace(/\D/g, '').length < 10) {
      mostrarErro('Informe seu WhatsApp com DDD.')
      inputTel.focus()
      return
    }
    btnEntrar.disabled = true
    try {
      const r = await fetch(endpoint + '/iniciar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ nome, telefone }),
      })
      const d = await r.json().catch(() => ({}))
      if (!r.ok) {
        mostrarErro(d.mensagem || d.detail || 'Não foi possível iniciar o chat agora.')
        return
      }
      salvarSessao({
        token: d.token,
        primeiro_nome: d.primeiro_nome,
        nome,
        telefone,
      })
      abrirTelaConversa(d.mensagens || [])
    } catch (_) {
      mostrarErro('Falha de conexão. Tente novamente ou chame pelo WhatsApp.')
    } finally {
      btnEntrar.disabled = false
    }
  })

  async function enviarTexto(texto) {
    const limpo = (texto || '').trim()
    if (!limpo || !sessao || enviando) return
    enviando = true
    btnEnviar.disabled = true
    inputTexto.value = ''
    sugestoes.hidden = true

    // Mostra a mensagem do paciente imediatamente na tela
    const bolhaTemp = document.createElement('div')
    bolhaTemp.className = 'wgt-bolha wgt-bolha-in'
    bolhaTemp.textContent = limpo
    listaMsgs.appendChild(bolhaTemp)
    digitando.hidden = false
    rolarParaFim()

    try {
      const r = await fetch(endpoint + '/mensagens', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ token: sessao.token, texto: limpo }),
      })
      const d = await r.json().catch(() => ({}))
      if (r.status === 401) {
        limparSessao()
        mostrarErro(d.mensagem || 'Sua sessão expirou. Informe seus dados novamente.')
        return
      }
      if (!r.ok) {
        const erroBolha = document.createElement('div')
        erroBolha.className = 'wgt-bolha wgt-bolha-out'
        erroBolha.textContent = d.mensagem || 'Não consegui enviar agora. Tente novamente ou use o botão WhatsApp.'
        listaMsgs.appendChild(erroBolha)
        rolarParaFim()
        return
      }
      desenharMensagens(d.mensagens || [])
    } catch (_) {
      const erroRede = document.createElement('div')
      erroRede.className = 'wgt-bolha wgt-bolha-out'
      erroRede.textContent = 'Conexão instável. Tente enviar novamente.'
      listaMsgs.appendChild(erroRede)
      rolarParaFim()
    } finally {
      digitando.hidden = true
      enviando = false
      btnEnviar.disabled = false
      inputTexto.focus()
    }
  }

  formEnvio.addEventListener('submit', (e) => {
    e.preventDefault()
    enviarTexto(inputTexto.value)
  })

  raiz.querySelectorAll('[data-wgt-chip]').forEach((chip) => {
    chip.addEventListener('click', () => enviarTexto(chip.getAttribute('data-wgt-chip')))
  })

  // Restaura sessão ativa da aba se ainda válida
  try {
    const guardada = JSON.parse(sessionStorage.getItem(chaveStorage) || 'null')
    if (guardada && guardada.token) {
      sessao = guardada
      abrirTelaConversa([])
    }
  } catch (_) {}
})()
