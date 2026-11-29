// Etapa 33: agenda no celular — a lista de UM dia (abre em hoje), com setas para trocar de dia.
// Usa a mesma busca da agenda da semana (mesma chave), então o tempo real e o cache valem igual.
import { useEffect, useMemo, useRef, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronLeft, ChevronRight, Inbox } from 'lucide-react'
import { api, type Consulta } from '../../lib/api'
import { useClinica } from '../../lib/clinica'
import { diaLegivel, hojeYmd, hora, partes, segundaDaSemana, somarDias } from '../../lib/formato'
import { useTermos } from '../../lib/termos'
import { SeloStatus } from './status'
import { bateCliente, FiltroCliente, type ClienteFiltro } from './FiltroCliente'

export function AgendaDia({ onConsulta, ir, onIrFeito }: {
  onConsulta: (c: Consulta) => void
  /** Sino (?consulta=) abre o dia e a consulta; CRM (?destaque=) abre na data e destaca o card. */
  ir?: { dia: string; consultaId: string | null; destaqueId?: string | null }
  onIrFeito?: () => void
}) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const tz = clinica.timezone
  const hoje = hojeYmd(tz)
  const [dia, setDia] = useState(() => ir?.dia ?? hoje)
  const [destaque, setDestaque] = useState<string | null>(() => ir?.destaqueId ?? null)
  const [clienteFiltro, setClienteFiltro] = useState<ClienteFiltro | null>(null)
  const [textoCliente, setTextoCliente] = useState('')
  const seletor = useRef<HTMLInputElement>(null)
  const segunda = segundaDaSemana(dia)

  const q = useQuery({
    queryKey: ['agenda', clinica.id, segunda],
    queryFn: () => api.get<Consulta[]>(`/clinics/${clinica.id}/appointments?de=${segunda}T00:00:00&ate=${somarDias(segunda, 7)}T00:00:00`),
    placeholderData: keepPreviousData,
  })

  useEffect(() => {
    if (!ir) return
    setDia(ir.dia)
    setClienteFiltro(null)
    setTextoCliente('')
    if (ir.destaqueId) setDestaque(ir.destaqueId)
  }, [ir])
  useEffect(() => {
    if (!ir || segunda !== segundaDaSemana(ir.dia) || !q.data || q.isFetching) return
    const c = ir.consultaId ? q.data.find((x) => x.id === ir.consultaId) : undefined
    if (c) onConsulta(c)
    onIrFeito?.()
  }, [ir, segunda, q.data, q.isFetching, onConsulta, onIrFeito])
  useEffect(() => {
    if (!destaque || !q.data) return
    const el = document.querySelector<HTMLElement>(`[data-consulta-alvo="${destaque}"]`)
    if (!el) return
    el.scrollIntoView({ block: 'center', behavior: 'smooth' })
    const t = setTimeout(() => setDestaque((atual) => (atual === destaque ? null : atual)), 4000)
    return () => clearTimeout(t)
  }, [destaque, q.data])

  function escolherCliente(c: ClienteFiltro) {
    setClienteFiltro(c)
    setTextoCliente('')
    const alvoData = c.proximaConsulta ?? c.ultimaConsulta
    if (alvoData) {
      const ymd = partes(alvoData, tz).ymd
      if (ymd !== dia) setDia(ymd)
    }
  }

  const temFiltroCliente = !!clienteFiltro || textoCliente.trim().length > 0
  const doDia = useMemo(
    () => (q.data ?? [])
      .filter((c) => partes(c.starts_at, tz).ymd === dia && bateCliente(c, clienteFiltro, textoCliente))
      .sort((a, b) => a.starts_at.localeCompare(b.starts_at)),
    [q.data, dia, tz, clienteFiltro, textoCliente],
  )
  const ativas = doDia.filter((c) => c.status !== 'cancelada').length

  function escolherData() {
    const el = seletor.current
    if (!el) return
    try { el.showPicker() } catch { el.click() }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2 rounded-2xl bg-surface p-2">
        <button type="button" aria-label="Dia anterior" onClick={() => setDia(somarDias(dia, -1))}
          className="grid size-10 place-items-center rounded-xl text-muted active:bg-surface-muted"><ChevronLeft className="size-5" /></button>
        <button type="button" onClick={escolherData} className="relative min-w-0 flex-1 text-center leading-tight">
          <div className="truncate font-semibold capitalize">{dia === hoje ? 'Hoje' : diaLegivel(dia)}</div>
          <div className="text-xs text-muted">{pal.contar(ativas)}</div>
          <input ref={seletor} type="date" value={dia} tabIndex={-1} aria-hidden onChange={(e) => e.target.value && setDia(e.target.value)}
            className="pointer-events-none absolute inset-0 opacity-0" />
        </button>
        <button type="button" aria-label="Próximo dia" onClick={() => setDia(somarDias(dia, 1))}
          className="grid size-10 place-items-center rounded-xl text-muted active:bg-surface-muted"><ChevronRight className="size-5" /></button>
      </div>
      <FiltroCliente
        cliente={clienteFiltro}
        texto={textoCliente}
        onTexto={setTextoCliente}
        onEscolher={escolherCliente}
        onLimpar={() => { setClienteFiltro(null); setTextoCliente('') }}
        className="w-full"
      />
      {dia !== hoje && (
        <button type="button" onClick={() => setDia(hoje)} className="flex items-center gap-1.5 self-center text-sm text-primary">
          <CalendarDays className="size-4" />Voltar para hoje
        </button>
      )}

      {q.isLoading && <p className="py-8 text-center text-sm text-muted">Carregando…</p>}
      {!q.isLoading && doDia.length === 0 && (
        <div className="flex flex-col items-center gap-2 py-12 text-center text-sm text-muted">
          <Inbox className="size-7 opacity-60" />
          {temFiltroCliente ? (
            <>
              <span>Nada marcado para {clienteFiltro ? clienteFiltro.nome : `"${textoCliente.trim()}"`} neste dia</span>
              <button type="button" onClick={() => { setClienteFiltro(null); setTextoCliente('') }} className="text-primary">
                Limpar filtro
              </button>
            </>
          ) : 'Nada marcado neste dia'}
        </div>
      )}
      <ul className="flex flex-col gap-2">
        {doDia.map((c) => (
          <li key={c.id}>
            <button type="button" data-consulta-alvo={destaque === c.id ? c.id : undefined}
              onClick={() => { if (destaque === c.id) setDestaque(null); onConsulta(c) }}
              className={`flex w-full items-stretch gap-3 rounded-2xl bg-surface p-3 text-left transition active:bg-surface-muted ${
                destaque === c.id ? 'ring-2 ring-primary' : 'ring-1 ring-line'
              } ${c.status === 'cancelada' ? 'opacity-60' : ''}`}>
              <div className="w-14 shrink-0 text-center leading-tight">
                <div className="font-semibold">{hora(c.starts_at, tz)}</div>
                <div className="text-xs text-muted">{hora(c.ends_at, tz)}</div>
              </div>
              <span className="w-1 shrink-0 rounded-full" style={{ background: c.cor ?? 'var(--primary)' }} />
              <div className="min-w-0 flex-1">
                <div className={`truncate font-medium ${c.status === 'cancelada' ? 'line-through' : ''}`}>{c.paciente ?? 'Sem nome'}</div>
                <div className="truncate text-sm text-muted">{c.procedimento} · {c.profissional}</div>
                <div className="mt-1.5"><SeloStatus status={c.status} /></div>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
