import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  Bot, BotOff, CalendarDays, CalendarPlus, Check, CheckCheck, Hand, MessageSquareOff, NotebookPen, Send, Sparkles,
  Stethoscope,
} from 'lucide-react'
import { AcoesArquivo } from './ArquivarContato'
import { ModalObservacoes } from './ModalObservacoes'
import { PainelTratamentos, Tags } from './Tratamentos'
import { ModalNovaConsulta } from './agenda/ModalNovaConsulta'
import { api, type CardCrm, type HandoffResumo, type MensagemChat, type Paciente, type TratamentosPaciente } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { dataCurta, dataHora, hora, partes, telefone } from '../lib/formato'
import { useAviso } from './Aviso'
import { Botao, Entrada, Modal, Selo, Vazio } from './ui'
import { useTermos } from '../lib/termos'

type ConversaResp = {
  conversa: { id: string; channel: string; status: 'ativa' | 'humano' | 'encerrada' } | null
  mensagens: MensagemChat[]
  ia_bloqueada?: boolean
  handoff?: HandoffResumo | null
}

export type ContatoConversa = Pick<CardCrm, 'id' | 'name' | 'phone'> & {
  consulta_id?: string | null
  proxima_consulta?: string | null
  procedimento?: string | null
  notas?: number
}

const AUTOR: Record<string, string> = { paciente: '', recepcao: 'Equipe', sistema: 'Sistema' }

/** Corpo reutilizável da conversa (usado tanto no ModalConversa quanto na página dedicada Conversas / Inbox). */
export function PainelConversa({
  card,
  modo = 'modal',
  onArquivado,
}: {
  card: ContatoConversa
  modo?: 'modal' | 'pagina'
  onArquivado?: () => void
}) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const navegar = useNavigate()
  const ia = clinica.nome_assistente
  const autor = (a: string) => (a === 'isis' ? ia : AUTOR[a])
  const aviso = useAviso()
  const tz = clinica.timezone
  const [texto, setTexto] = useState('')
  const listaRef = useRef<HTMLDivElement>(null)

  const q = useQuery({
    queryKey: ['chat', 'painel', card.id],
    queryFn: () => api.get<ConversaResp>(`/clinics/${clinica.id}/patients/${card.id}/conversation`),
  })
  const conversa = q.data?.conversa
  const base = conversa ? `/clinics/${clinica.id}/conversations/${conversa.id}` : ''
  const trat = useQuery({
    queryKey: ['tratamentos', clinica.id, card.id],
    queryFn: () => api.get<TratamentosPaciente>(`/clinics/${clinica.id}/patients/${card.id}/tratamentos`),
  })
  const [verTratamento, setVerTratamento] = useState(false)
  const [verNotas, setVerNotas] = useState(false)
  const [marcando, setMarcando] = useState(false)
  const previaMarcar = useMemo(() => ({ telefone: card.phone, nome: card.name ?? undefined }), [card.phone, card.name])

  const qc = useQueryClient()
  const recarregar = () => ['chat', 'conversas', 'kanban', 'pacientes', 'dashboard', 'notificacoes'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))

  const iniciar = useMutation({
    mutationFn: (t: string) => api.post(`/clinics/${clinica.id}/patients/${card.id}/conversation/start`, { texto: t }),
    onSuccess: () => { setTexto(''); recarregar(); aviso.ok('Conversa iniciada pelo WhatsApp. Ela fica em atendimento manual.') },
    onError: aviso.erro,
  })
  const assumir = useMutation({
    mutationFn: () => api.post(`${base}/takeover`),
    onSuccess: () => { recarregar(); aviso.ok(`Você assumiu a conversa. A assistente ${ia} está pausada.`) },
    onError: aviso.erro,
  })
  const devolver = useMutation({
    mutationFn: () => api.post(`${base}/release`),
    onSuccess: () => { recarregar(); aviso.ok(`Conversa devolvida para a assistente ${ia}.`) },
    onError: aviso.erro,
  })
  const mudarBlacklist = useMutation({
    mutationFn: (bloquear: boolean) => api.patch(`/clinics/${clinica.id}/patients/${card.id}`, { ia_bloqueada: bloquear }),
    onSuccess: (_, bloquear) => {
      recarregar()
      aviso.ok(bloquear
        ? `Contato adicionado à blacklist da IA. ${ia} não vai responder; a equipe continua recebendo notificações.`
        : `Contato removido da blacklist da IA. ${ia} pode voltar a responder.`)
    },
    onError: aviso.erro,
  })
  const responder = useMutation({
    mutationFn: (t: string) => api.post(`${base}/reply`, { texto: t }),
    onSuccess: () => { setTexto(''); recarregar(); aviso.ok('Mensagem enviada.') },
    onError: aviso.erro,
  })
  const sugerir = useMutation({
    mutationFn: () => api.post<{ motivo: string | null; resumo: string | null; sugestao: string }>(`${base}/sugerir`),
    onSuccess: (r) => {
      setTexto(r.sugestao)
      qc.invalidateQueries({ queryKey: ['chat', 'painel', card.id] })
      qc.invalidateQueries({ queryKey: ['conversas', clinica.id] })
      aviso.ok('Sugestão preenchida no campo abaixo — revise e envie.')
    },
    onError: aviso.erro,
  })

  const abertos = (trat.data?.tratamentos ?? []).filter((t) => t.status === 'em_andamento' || t.status === 'aguardando')

  useEffect(() => {
    const el = listaRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [q.data?.mensagens.length, card.id])
  useEffect(() => {
    setTexto('')
  }, [card.id])

  function enviar(e: FormEvent) {
    e.preventDefault()
    if (texto.trim()) responder.mutate(texto.trim())
  }

  const manual = conversa?.status === 'humano'
  const iaBloqueada = !!q.data?.ia_bloqueada
  const handoff = q.data?.handoff

  return (
    <div className={modo === 'pagina' ? 'flex h-full min-h-0 min-w-0 flex-col' : 'min-w-0'}>
      <div className="mb-3 flex min-w-0 flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm text-muted">
          <span>{telefone(card.phone)}</span>
          {conversa && <Selo>{conversa.channel === 'web' ? 'Chat web' : 'WhatsApp'}</Selo>}
          {iaBloqueada
            ? <Selo cor="vermelho"><BotOff className="size-3" />Blacklist da IA</Selo>
            : conversa && (manual ? <Selo cor="ambar"><Hand className="size-3" />Atendimento manual</Selo> : <Selo><Bot className="size-3" />{ia} respondendo</Selo>)}
          {card.proxima_consulta && card.consulta_id && (
            <button
              type="button"
              onClick={() => navegar(`/agenda?dia=${partes(card.proxima_consulta!, tz).ymd}&destaque=${card.consulta_id}`)}
              className="inline-flex items-center gap-1 rounded-lg bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary hover:opacity-85"
              title="Abrir na agenda"
            >
              <CalendarDays className="size-3" />
              {dataHora(card.proxima_consulta, tz)}{card.procedimento ? ` · ${card.procedimento}` : ''}
            </button>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {modo === 'pagina' && (
            <>
              <Botao variante="secundario" onClick={() => setMarcando(true)} className="!px-3 !py-1.5 text-xs">
                <CalendarPlus className="size-3.5" />Marcar
              </Botao>
              <Botao variante="secundario" onClick={() => setVerNotas(true)} className="!px-3 !py-1.5 text-xs">
                <NotebookPen className="size-3.5" />Notas
                {(card.notas ?? 0) > 0 && <span className="rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-contrast">{card.notas}</span>}
              </Botao>
            </>
          )}
          <Botao variante="secundario" onClick={() => setVerTratamento(true)} className={modo === 'pagina' ? '!px-3 !py-1.5 text-xs' : ''}>
            <Stethoscope className="size-4" />Tratamento
            {abertos.length > 0 && <span className="rounded-full bg-primary px-1.5 text-[11px] font-semibold text-primary-contrast">{abertos.length}</span>}
          </Botao>
          {iaBloqueada ? (
            <Botao variante="secundario" disabled={mudarBlacklist.isPending} onClick={() => mudarBlacklist.mutate(false)} className={modo === 'pagina' ? '!px-3 !py-1.5 text-xs' : ''}>
              <Bot className="size-4" />Tirar da blacklist
            </Botao>
          ) : (
            <>
              {conversa && (manual
                ? <Botao variante="secundario" disabled={devolver.isPending} onClick={() => devolver.mutate()} className={modo === 'pagina' ? '!px-3 !py-1.5 text-xs' : ''}><Bot className="size-4" />Devolver para {ia}</Botao>
                : <Botao variante="secundario" disabled={assumir.isPending} onClick={() => assumir.mutate()} className={modo === 'pagina' ? '!px-3 !py-1.5 text-xs' : ''}><Hand className="size-4" />Assumir conversa</Botao>)}
              <Botao variante="secundario" disabled={mudarBlacklist.isPending} onClick={() => mudarBlacklist.mutate(true)} className={modo === 'pagina' ? '!px-3 !py-1.5 text-xs' : ''}>
                <BotOff className="size-4" />Blacklist IA
              </Botao>
            </>
          )}
          <AcoesArquivo contato={card} onFeito={() => onArquivado?.()} />
        </div>
      </div>

      <Tags tags={trat.data?.tags} className="mb-2.5 flex" />

      {/* Issue #5: Resumo automático da IA no handoff */}
      {manual && (handoff?.resumo || handoff?.motivo) && (
        <div className="mb-3 flex items-start gap-2.5 rounded-2xl border border-primary/25 bg-primary-soft/50 px-3.5 py-2.5 text-sm">
          <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-primary">Resumo da transferência</span>
              {handoff.motivo && <Selo cor="ambar">{handoff.motivo}</Selo>}
            </div>
            {handoff.resumo && <p className="mt-0.5 break-words text-xs leading-relaxed text-text [overflow-wrap:anywhere]">{handoff.resumo}</p>}
          </div>
        </div>
      )}

      <Modal titulo={`Tratamento · ${card.name ?? telefone(card.phone)}`} aberto={verTratamento} onFechar={() => setVerTratamento(false)} largura="max-w-xl">
        <PainelTratamentos pacienteId={card.id} />
      </Modal>
      {verNotas && (
        <ModalObservacoes
          paciente={{ id: card.id, name: card.name, phone: card.phone } as Paciente}
          onFechar={() => setVerNotas(false)}
        />
      )}

      <div ref={listaRef} className={`${modo === 'pagina' ? 'min-h-0 flex-1' : 'h-[44vh]'} min-w-0 space-y-2 overflow-x-hidden overflow-y-auto rounded-2xl bg-surface-muted p-3`}>
        {!q.data?.mensagens.length && <Vazio icone={<MessageSquareOff className="size-8" />} texto={q.isLoading ? 'Carregando…' : `Este ${pal.cliente} ainda não conversou.`} />}
        {q.data?.mensagens.map((m) => (
          <div key={m.id} className={`flex min-w-0 ${m.direction === 'in' ? 'justify-start' : 'justify-end'}`}>
            <div className={`min-w-0 max-w-[80%] rounded-2xl px-3 py-2 text-sm ${m.direction === 'in' ? 'bg-surface' : m.author === 'recepcao' ? 'bg-[#fcf1dc] text-[#5c4108]' : 'bg-primary-soft'}`}>
              {autor(m.author) && <p className="mb-0.5 text-[11px] font-semibold opacity-70">{autor(m.author)}</p>}
              <p className="whitespace-pre-line break-words [overflow-wrap:anywhere]">{m.content}</p>
              <p className="mt-1 flex items-center justify-end gap-1 text-[10px]">
                {m.canal && conversa && m.canal !== conversa.channel && (
                  <span className="rounded bg-black/5 px-1 py-0.2 opacity-70 dark:bg-white/10">
                    {m.canal === 'web' ? 'site' : 'WhatsApp'}
                  </span>
                )}
                <span className="opacity-60">{dataCurta(m.created_at, tz)} {hora(m.created_at, tz)}</span>
                {m.entrega && <Entrega e={m.entrega} />}
              </p>
            </div>
          </div>
        ))}
      </div>

      {!conversa && !q.isLoading && (
        <div className="mt-3 space-y-3">
          <p className="text-xs text-muted">A assistente só responde quando o paciente escreve. Para puxar a conversa, use uma das ações abaixo.</p>
          <form onSubmit={(e) => { e.preventDefault(); if (texto.trim()) iniciar.mutate(texto.trim()) }} className="flex gap-2">
            <Entrada className="flex-1" value={texto} onChange={(e) => setTexto(e.target.value)} maxLength={2000}
              placeholder="Escreva a primeira mensagem (sai pelo WhatsApp da clínica)" />
            <Botao type="submit" aria-label="Iniciar conversa" disabled={!texto.trim() || iniciar.isPending}><Send className="size-4" /></Botao>
          </form>
          <Botao variante="secundario" onClick={() => setMarcando(true)}><CalendarPlus className="size-4" />Marcar {pal.atendimento}</Botao>
        </div>
      )}
      <ModalNovaConsulta aberto={marcando} onFechar={() => setMarcando(false)} previa={previaMarcar} />

      {conversa && (
        <form onSubmit={enviar} className="mt-3 flex flex-wrap items-center gap-2">
          {clinica.ia_ativa && (q.data?.mensagens.length ?? 0) > 0 && (
            <Botao
              variante="secundario"
              disabled={sugerir.isPending}
              onClick={() => sugerir.mutate()}
              title="Gerar resumo e sugerir rascunho de resposta com IA"
              className="!px-3"
            >
              <Sparkles className="size-4 text-primary" />
              <span className="hidden sm:inline">{sugerir.isPending ? 'Sugerindo…' : 'Sugerir resposta'}</span>
            </Botao>
          )}
          <Entrada className="min-w-0 flex-1" value={texto} onChange={(e) => setTexto(e.target.value)} maxLength={2000}
            placeholder={manual ? 'Responder como equipe da clínica' : 'Responder (isso pausa a assistente nesta conversa)'} />
          <Botao type="submit" aria-label="Enviar resposta" disabled={!texto.trim() || responder.isPending}><Send className="size-4" /></Botao>
        </form>
      )}
    </div>
  )
}

/** Conversa do paciente em janela modal (CRM, Dashboard e Sino). */
export function ModalConversa({ card, onFechar }: { card: ContatoConversa | null; onFechar: () => void }) {
  if (!card) return null
  return (
    <Modal titulo={card.name ?? telefone(card.phone)} aberto onFechar={onFechar} largura="max-w-2xl">
      <PainelConversa card={card} modo="modal" onArquivado={onFechar} />
    </Modal>
  )
}

/** D85: ✓ enviada · ✓✓ entregue · ✓✓ azul lida — como no WhatsApp. */
function Entrega({ e }: { e: 'enviada' | 'entregue' | 'lida' }) {
  const rotulo = { enviada: 'Enviada', entregue: 'Entregue', lida: 'Lida' }[e]
  return (
    <span title={rotulo} aria-label={rotulo} className={e === 'lida' ? 'text-[#2f8be6] dark:text-[#6cb4f5]' : 'opacity-60'}>
      {e === 'enviada' ? <Check className="size-3.5" /> : <CheckCheck className="size-3.5" />}
    </span>
  )
}
