import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, User, X } from 'lucide-react'
import { api, type Consulta, type Paciente } from '../../lib/api'
import { useClinica } from '../../lib/clinica'
import { dataHora, telefone } from '../../lib/formato'
import { useTermos } from '../../lib/termos'

export type ClienteFiltro = {
  id: string
  nome: string
  telefone: string
  proximaConsulta: string | null
  ultimaConsulta: string | null
}

const normalizar = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
const digitos = (s: string) => s.replace(/\D/g, '')

/** Confere se a consulta bate com o cliente escolhido ou com o texto digitado (nome ou telefone). */
export function bateCliente(c: Consulta, cliente: ClienteFiltro | null, texto: string): boolean {
  if (cliente) return c.patient_id === cliente.id
  const t = texto.trim()
  if (!t) return true
  if (c.paciente && normalizar(c.paciente).includes(normalizar(t))) return true
  const d = digitos(t)
  return d.length > 0 && digitos(c.telefone).includes(d)
}

/** Filtro de cliente da Agenda (issue #2): filtra ao digitar e permite escolher um cliente para ir direto à data dele. */
export function FiltroCliente({
  cliente,
  texto,
  onTexto,
  onEscolher,
  onLimpar,
  className = '',
}: {
  cliente: ClienteFiltro | null
  texto: string
  onTexto: (v: string) => void
  onEscolher: (c: ClienteFiltro) => void
  onLimpar: () => void
  className?: string
}) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const [termo, setTermo] = useState('')
  const [aberto, setAberto] = useState(false)
  const caixa = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const t = setTimeout(() => setTermo(texto.trim()), 250)
    return () => clearTimeout(t)
  }, [texto])

  useEffect(() => {
    if (!aberto) return
    const fora = (e: MouseEvent) => {
      if (caixa.current && !caixa.current.contains(e.target as Node)) setAberto(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAberto(false)
    }
    document.addEventListener('mousedown', fora)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', fora)
      document.removeEventListener('keydown', esc)
    }
  }, [aberto])

  const q = useQuery({
    queryKey: ['pacientes', clinica.id, 'busca-agenda', termo],
    queryFn: () => api.get<Paciente[]>(`/clinics/${clinica.id}/patients?busca=${encodeURIComponent(termo)}`),
    enabled: !cliente && termo.length >= 2,
  })

  if (cliente) {
    return (
      <div className="inline-flex max-w-full items-center gap-1.5 self-start rounded-full border border-primary/40 bg-primary-soft px-3 py-1 text-xs font-medium text-primary">
        <User className="size-3.5 shrink-0" aria-hidden />
        <span className="truncate">{cliente.nome}</span>
        <button
          type="button"
          onClick={onLimpar}
          aria-label={`Remover filtro de ${pal.cliente}`}
          className="ml-0.5 rounded-full p-0.5 transition hover:bg-primary/15"
        >
          <X className="size-3.5" />
        </button>
      </div>
    )
  }

  const achados = (q.data ?? []).slice(0, 8)
  const mostrarLista = aberto && termo.length >= 2

  return (
    <div ref={caixa} className={`relative ${className}`}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" aria-hidden />
      <input
        type="text"
        value={texto}
        onFocus={() => setAberto(true)}
        onChange={(e) => { onTexto(e.target.value); setAberto(true) }}
        placeholder={`Filtrar ${pal.cliente}…`}
        aria-label={`Filtrar ${pal.cliente} na agenda`}
        className="w-full rounded-full border border-line bg-surface py-1 pl-8 pr-7 text-xs outline-none transition placeholder:text-muted focus:border-primary"
      />
      {texto && (
        <button
          type="button"
          onClick={() => { onTexto(''); setTermo(''); setAberto(false) }}
          aria-label="Limpar busca"
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full p-0.5 text-muted hover:text-text"
        >
          <X className="size-3.5" />
        </button>
      )}
      {mostrarLista && (
        <ul className="absolute left-0 z-30 mt-1.5 w-72 max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl bg-surface shadow-lg ring-1 ring-line">
          {q.isLoading ? (
            <li className="px-3 py-2 text-xs text-muted">Buscando…</li>
          ) : achados.length === 0 ? (
            <li className="px-3 py-2 text-xs text-muted">Nenhum {pal.cliente} encontrado.</li>
          ) : (
            achados.map((p) => {
              const quando = p.proxima_consulta
                ? `Próxim${pal.o}: ${dataHora(p.proxima_consulta, clinica.timezone)}`
                : p.ultima_consulta
                  ? `Últim${pal.o}: ${dataHora(p.ultima_consulta, clinica.timezone)}`
                  : null
              return (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onEscolher({
                        id: p.id,
                        nome: p.name ?? telefone(p.phone),
                        telefone: p.phone,
                        proximaConsulta: p.proxima_consulta,
                        ultimaConsulta: p.ultima_consulta,
                      })
                      setTermo('')
                      setAberto(false)
                    }}
                    className="block w-full px-3 py-2 text-left text-xs hover:bg-surface-muted"
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-text">{p.name ?? 'Sem nome'}</span>
                      <span className="shrink-0 text-muted">{telefone(p.phone)}</span>
                    </span>
                    {quando && <span className="mt-0.5 block text-[11px] text-muted">{quando}</span>}
                  </button>
                </li>
              )
            })
          )}
        </ul>
      )}
    </div>
  )
}
