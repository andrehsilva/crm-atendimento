import { useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { ArrowLeft, Bot, BotOff, Hand, Inbox, MessagesSquare, Search, Sparkles } from 'lucide-react'
import { api, type ItemConversa } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { useCelular } from '../lib/celular'
import { dataCurta, hojeYmd, hora, partes, telefone } from '../lib/formato'
import { Retrato } from '../components/Imagem'
import { PainelConversa } from '../components/ModalConversa'
import { PageHeader } from '../components/PageHeader'
import { Entrada, Selo, Vazio } from '../components/ui'

type Filtro = 'todas' | 'esperando' | 'ia' | 'blacklist'
const LISTA_VAZIA: ItemConversa[] = []

const normalizar = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

function quandoCurto(iso: string, tz: string, hoje: string): string {
  const p = partes(iso, tz)
  return p.ymd === hoje ? hora(iso, tz) : dataCurta(iso, tz)
}

export function Conversas() {
  const { clinica } = useClinica()
  const celular = useCelular()
  const tz = clinica.timezone
  const hoje = hojeYmd(tz)
  const [params, setParams] = useSearchParams()
  const pacienteParam = params.get('paciente')

  const [filtro, setFiltro] = useState<Filtro>('todas')
  const [busca, setBusca] = useState('')
  const [selecionadoId, setSelecionadoId] = useState<string | null>(pacienteParam)

  const q = useQuery({
    queryKey: ['conversas', clinica.id],
    queryFn: () => api.get<ItemConversa[]>(`/clinics/${clinica.id}/conversations`),
    placeholderData: keepPreviousData,
  })
  const todas = q.data ?? LISTA_VAZIA

  useEffect(() => {
    if (!pacienteParam) return
    setSelecionadoId(pacienteParam)
    setParams({}, { replace: true })
  }, [pacienteParam, setParams])

  const contagens = useMemo(() => ({
    todas: todas.length,
    esperando: todas.filter((c) => c.esperando_equipe).length,
    ia: todas.filter((c) => c.status === 'ativa' && !c.ia_bloqueada).length,
    blacklist: todas.filter((c) => c.ia_bloqueada).length,
  }), [todas])

  const filtradas = useMemo(() => {
    const termo = normalizar(busca.trim())
    const dig = busca.replace(/\D/g, '')
    return todas.filter((c) => {
      if (filtro === 'esperando' && !c.esperando_equipe) return false
      if (filtro === 'ia' && !(c.status === 'ativa' && !c.ia_bloqueada)) return false
      if (filtro === 'blacklist' && !c.ia_bloqueada) return false
      if (!termo) return true
      if (c.name && normalizar(c.name).includes(termo)) return true
      if (dig && c.phone.replace(/\D/g, '').includes(dig)) return true
      if (c.ultima_mensagem && normalizar(c.ultima_mensagem).includes(termo)) return true
      if (c.handoff?.resumo && normalizar(c.handoff.resumo).includes(termo)) return true
      if (c.handoff?.motivo && normalizar(c.handoff.motivo).includes(termo)) return true
      return false
    })
  }, [todas, filtro, busca])

  // No desktop, se nenhuma estiver selecionada (ou saiu da lista), abre a primeira automaticamente
  const ativa = useMemo(() => {
    const achada = todas.find((c) => c.patient_id === selecionadoId)
    if (achada) return achada
    return !celular ? (filtradas[0] ?? null) : null
  }, [todas, filtradas, selecionadoId, celular])

  const abas: { id: Filtro; rotulo: string; n: number }[] = [
    { id: 'todas', rotulo: 'Todas', n: contagens.todas },
    { id: 'esperando', rotulo: 'Esperando', n: contagens.esperando },
    { id: 'ia', rotulo: 'Com a IA', n: contagens.ia },
    { id: 'blacklist', rotulo: 'Blacklist', n: contagens.blacklist },
  ]

  const renderLista = (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2.5 border-b border-line p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <Entrada
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar nome, telefone ou mensagem…"
            className="w-full !py-1.5 pl-9 text-xs"
          />
        </div>
        <div role="tablist" aria-label="Filtro de conversas" className="flex flex-wrap gap-1">
          {abas.map((a) => (
            <button
              key={a.id}
              type="button"
              role="tab"
              aria-selected={filtro === a.id}
              onClick={() => setFiltro(a.id)}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition ${
                filtro === a.id
                  ? 'bg-primary text-primary-contrast'
                  : 'bg-surface-muted text-muted hover:text-text'
              }`}
            >
              {a.rotulo}
              {a.n > 0 && (
                <span className={`rounded-full px-1.5 text-[10px] font-semibold ${
                  filtro === a.id ? 'bg-white/25' : a.id === 'esperando' ? 'bg-red-500 text-white' : 'bg-surface text-muted'
                }`}>
                  {a.n}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {q.isLoading ? (
          <p className="p-6 text-center text-sm text-muted">Carregando conversas…</p>
        ) : filtradas.length === 0 ? (
          <Vazio icone={<Inbox className="size-8" />} texto="Nenhuma conversa neste filtro." />
        ) : (
          <ul className="divide-y divide-line">
            {filtradas.map((c) => {
              const selecionada = ativa?.patient_id === c.patient_id && (!celular || !!selecionadoId)
              const nome = c.name ?? telefone(c.phone)
              const prefixo = c.ultima_direcao === 'out'
                ? (c.ultimo_autor === 'recepcao' ? 'Equipe: ' : `${clinica.nome_assistente}: `)
                : ''
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => setSelecionadoId(c.patient_id)}
                    className={`flex w-full items-start gap-3 px-3.5 py-3 text-left transition ${
                      selecionada ? 'bg-primary-soft/60' : 'hover:bg-surface-muted/70'
                    }`}
                  >
                    <Retrato
                      nome={c.name}
                      src={c.foto_versao ? `/api/clinics/${clinica.id}/patients/${c.patient_id}/foto?v=${c.foto_versao}` : null}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`truncate text-sm ${c.esperando_equipe ? 'font-bold' : 'font-medium'}`}>{nome}</span>
                        <span className="shrink-0 text-[11px] text-muted">{quandoCurto(c.last_message_at, tz, hoje)}</span>
                      </div>
                      <p className={`mt-0.5 truncate text-xs ${c.esperando_equipe ? 'font-medium text-text' : 'text-muted'}`}>
                        {c.ultima_mensagem ? `${prefixo}${c.ultima_mensagem}` : 'Sem mensagens'}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1">
                        {c.esperando_equipe ? (
                          <Selo cor="vermelho"><Hand className="size-3" />Esperando equipe</Selo>
                        ) : c.ia_bloqueada ? (
                          <Selo cor="vermelho"><BotOff className="size-3" />Blacklist</Selo>
                        ) : c.status === 'humano' ? (
                          <Selo cor="ambar"><Hand className="size-3" />Manual</Selo>
                        ) : (
                          <Selo><Bot className="size-3" />{clinica.nome_assistente}</Selo>
                        )}
                        {c.handoff?.motivo && (
                          <Selo cor="ambar"><Sparkles className="size-3" />{c.handoff.motivo}</Selo>
                        )}
                      </div>
                    </div>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )

  if (celular) {
    if (ativa && selecionadoId) {
      return (
        <div className="flex h-[calc(100vh-148px)] flex-col rounded-2xl bg-surface p-3">
          <div className="mb-2 flex items-center gap-2 border-b border-line pb-2">
            <button
              type="button"
              onClick={() => setSelecionadoId(null)}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-primary active:bg-primary-soft"
            >
              <ArrowLeft className="size-4" />Voltar
            </button>
            <span className="truncate font-semibold">{ativa.name ?? telefone(ativa.phone)}</span>
          </div>
          <div className="min-h-0 min-w-0 flex-1">
            <PainelConversa
              card={{
                id: ativa.patient_id,
                name: ativa.name,
                phone: ativa.phone,
                consulta_id: ativa.consulta_id,
                proxima_consulta: ativa.proxima_consulta,
                procedimento: ativa.procedimento,
                notas: ativa.notas,
              }}
              modo="pagina"
              onArquivado={() => setSelecionadoId(null)}
            />
          </div>
        </div>
      )
    }
    return (
      <div className="flex h-[calc(100vh-148px)] flex-col">
        <h1 className="mb-2 text-2xl font-bold tracking-tight">Conversas</h1>
        <div className="min-h-0 flex-1 overflow-clip rounded-2xl bg-surface ring-1 ring-line">
          {renderLista}
        </div>
      </div>
    )
  }

  return (
    <>
      <PageHeader
        titulo="Conversas"
        subtitulo="Caixa de entrada unificada do WhatsApp e chat — quem aguarda resposta da equipe aparece primeiro"
      />
      <div className="grid h-[calc(100vh-205px)] min-h-[540px] grid-cols-1 overflow-clip rounded-3xl bg-surface ring-1 ring-line md:grid-cols-[22rem_minmax(0,1fr)]">
        <aside className="min-h-0 min-w-0 border-r border-line">
          {renderLista}
        </aside>
        <section className="flex min-h-0 min-w-0 flex-col overflow-hidden p-5">
          {!ativa ? (
            <div className="grid flex-1 place-items-center">
              <Vazio icone={<MessagesSquare className="size-9" />} texto="Selecione uma conversa ao lado para atender." />
            </div>
          ) : (
            <>
              <div className="mb-2 flex min-w-0 items-center justify-between gap-3 border-b border-line pb-2.5">
                <h2 className="truncate text-lg font-semibold">{ativa.name ?? telefone(ativa.phone)}</h2>
              </div>
              <div className="min-h-0 min-w-0 flex-1">
                <PainelConversa
                  card={{
                    id: ativa.patient_id,
                    name: ativa.name,
                    phone: ativa.phone,
                    consulta_id: ativa.consulta_id,
                    proxima_consulta: ativa.proxima_consulta,
                    procedimento: ativa.procedimento,
                    notas: ativa.notas,
                  }}
                  modo="pagina"
                  onArquivado={() => setSelecionadoId(null)}
                />
              </div>
            </>
          )}
        </section>
      </div>
    </>
  )
}
