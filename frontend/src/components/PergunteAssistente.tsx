import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation } from '@tanstack/react-query'
import { Eraser, Loader2, SendHorizontal, Sparkles, X } from 'lucide-react'
import { api } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { useTermos } from '../lib/termos'
import { Formatado } from './TextoRico'

type Fala = { autor: 'equipe' | 'assistente'; texto: string }

/** Etapa 30 + Issue #9: assistente consultiva interna da equipe (acessa fichas, observações, conversas, agenda livre e indicadores). */
export function PergunteAssistente({ onFechar }: { onFechar: () => void }) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const chaveSessao = `isis_pergunte_${clinica.id}`

  const [falas, setFalas] = useState<Fala[]>(() => {
    try {
      const salvo = sessionStorage.getItem(chaveSessao)
      return salvo ? (JSON.parse(salvo) as Fala[]) : []
    } catch {
      return []
    }
  })
  const [texto, setTexto] = useState('')
  const fim = useRef<HTMLDivElement>(null)
  const campo = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    try {
      if (falas.length) sessionStorage.setItem(chaveSessao, JSON.stringify(falas.slice(-24)))
      else sessionStorage.removeItem(chaveSessao)
    } catch {
      // ignora modo privado sem storage
    }
  }, [falas, chaveSessao])

  const perguntar = useMutation({
    mutationFn: (mensagens: Fala[]) =>
      api.post<{ resposta: string }>(`/clinics/${clinica.id}/pergunte`, { mensagens: mensagens.slice(-14) }),
    onSuccess: (r) => setFalas((f) => [...f, { autor: 'assistente', texto: r.resposta }]),
    onError: (e) => setFalas((f) => [...f, { autor: 'assistente', texto: e instanceof Error ? e.message : 'Não consegui responder agora.' }]),
  })

  useEffect(() => { fim.current?.scrollIntoView({ behavior: 'smooth' }) }, [falas, perguntar.isPending])
  useEffect(() => { campo.current?.focus() }, [])
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onFechar()
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [onFechar])

  function enviar(pergunta: string) {
    const t = pergunta.trim()
    if (!t || perguntar.isPending) return
    const novas: Fala[] = [...falas, { autor: 'equipe', texto: t }]
    setFalas(novas)
    setTexto('')
    perguntar.mutate(novas)
  }

  const gruposSugestoes = [
    {
      categoria: 'Gestão e consultoria',
      itens: [
        'Faça um diagnóstico dos últimos 30 dias e sugira onde podemos melhorar.',
        'Quais horários vagos temos nos próximos 3 dias e quem podemos chamar?',
      ],
    },
    {
      categoria: `${pal.Clientes} e operação`,
      itens: [
        `Quem está aguardando resposta da equipe agora nas conversas?`,
        `Quais ${pal.clientes} sumiram há mais de 6 meses sem retorno marcado?`,
      ],
    },
  ]

  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end bg-black/35 backdrop-blur-[1px]" onMouseDown={onFechar}>
      <section role="dialog" aria-modal="true" aria-label="Perguntar à assistente"
        className="flex h-full w-full max-w-lg flex-col border-l border-line bg-surface shadow-2xl"
        onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center gap-3 border-b border-line px-5 py-4">
          <div className="grid size-9 place-items-center rounded-xl bg-primary-soft text-primary">
            <Sparkles className="size-5" />
          </div>
          <div className="min-w-0 flex-1 leading-tight">
            <h2 className="font-semibold">Consultoria da {clinica.nome_assistente}</h2>
            <p className="text-xs text-muted">Consulta fichas, observações, conversas, agenda e indicadores da {clinica.name}.</p>
          </div>
          {falas.length > 0 && (
            <button type="button" title="Nova conversa" aria-label="Limpar conversa" onClick={() => setFalas([])}
              className="rounded-lg p-1.5 text-muted hover:bg-surface-muted hover:text-text"><Eraser className="size-5" /></button>
          )}
          <button type="button" title="Fechar" aria-label="Fechar" onClick={onFechar}
            className="rounded-lg p-1.5 text-muted hover:bg-surface-muted hover:text-text"><X className="size-5" /></button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {falas.length === 0 && (
            <div className="space-y-4 text-sm">
              <div className="rounded-2xl border border-line bg-surface-muted/50 px-3.5 py-3 text-xs leading-relaxed text-muted">
                Peça desde a <strong className="text-text">ficha completa e observações internas</strong> de um {pal.cliente}
                {' '}até diagnósticos de comparecimento, horários livres na semana ou sugestões de ação para a equipe.
              </div>
              {gruposSugestoes.map((g) => (
                <div key={g.categoria} className="space-y-1.5">
                  <p className="text-xs font-semibold uppercase tracking-wide text-muted">{g.categoria}</p>
                  <div className="flex flex-col gap-2">
                    {g.itens.map((s) => (
                      <button key={s} type="button" onClick={() => enviar(s)}
                        className="rounded-xl border border-line px-3.5 py-2.5 text-left text-sm transition hover:border-primary hover:bg-primary-soft hover:text-primary">
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
          {falas.map((f, i) => (
            <div key={i} className={`flex ${f.autor === 'equipe' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[88%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                f.autor === 'equipe' ? 'bg-primary text-primary-contrast' : 'border border-line bg-surface-muted/70 text-text'}`}>
                {f.autor === 'equipe' ? <span className="whitespace-pre-wrap">{f.texto}</span> : <Formatado texto={f.texto} />}
              </div>
            </div>
          ))}
          {perguntar.isPending && (
            <div className="flex items-center gap-2 text-sm text-muted"><Loader2 className="size-4 animate-spin" />Analisando dados da clínica…</div>
          )}
          <div ref={fim} />
        </div>

        <form className="flex items-end gap-2 border-t border-line p-4" onSubmit={(e) => { e.preventDefault(); enviar(texto) }}>
          <textarea ref={campo} rows={2} value={texto} maxLength={2000}
            placeholder={`Ex.: quais as observações e o histórico do ${pal.cliente} André?`}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar(texto) } }}
            className="min-h-[44px] flex-1 resize-none rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-primary" />
          <button type="submit" disabled={!texto.trim() || perguntar.isPending} aria-label="Enviar pergunta" title="Enviar"
            className="grid size-11 place-items-center rounded-xl bg-primary text-primary-contrast disabled:opacity-50">
            <SendHorizontal className="size-5" />
          </button>
        </form>
      </section>
    </div>,
    document.body,
  )
}
