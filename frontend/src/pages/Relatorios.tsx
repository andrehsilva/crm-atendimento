import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  Bot,
  Cake,
  CalendarX,
  Contact,
  Download,
  FileSpreadsheet,
  Filter,
  Send,
  ShieldCheck,
  TrendingUp,
  UserPlus,
  UserRoundSearch,
  type LucideIcon,
} from 'lucide-react'
import { PageHeader } from '../components/PageHeader'
import { Entrada, Secao, Seletor } from '../components/ui'
import { api, type ResumoRelatorios } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { hojeYmd } from '../lib/formato'
import { useTermos } from '../lib/termos'

type Tipo =
  | 'producao'
  | 'atendimentos'
  | 'convenios'
  | 'tratamentos'
  | 'recall'
  | 'faltas'
  | 'aniversariantes'
  | 'conversao'
  | 'pacientes'
  | 'assistente'
  | 'mensagens'

type Periodo = 'mes' | 'mes_passado' | '3meses' | 'outro'
type Categoria = 'clinica' | 'retencao' | 'comercial' | 'automacao'

function intervalo(p: Periodo, hoje: string, de: string, ate: string): [string, string] {
  const [a, m] = hoje.split('-').map(Number)
  const ymd = (y: number, mm: number, d: number) => new Date(Date.UTC(y, mm - 1, d)).toISOString().slice(0, 10)
  if (p === 'mes') return [ymd(a, m, 1), hoje]
  if (p === 'mes_passado') return [ymd(a, m - 1, 1), ymd(a, m, 0)]
  if (p === '3meses') return [ymd(a, m - 2, 1), hoje]
  return [de || hoje, ate || hoje]
}

const moeda = (v: number) =>
  v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 })

type ItemRelatorio = {
  tipo: Tipo
  categoria: Categoria
  titulo: string
  resumo: string
  abas: string[]
  icone: LucideIcon
}

const PERIODOS: { id: Periodo; rotulo: string }[] = [
  { id: 'mes', rotulo: 'Este mês' },
  { id: 'mes_passado', rotulo: 'Mês passado' },
  { id: '3meses', rotulo: '3 meses' },
  { id: 'outro', rotulo: 'Personalizado' },
]

/** Etapa 15A + Issue #10: central executiva de relatórios organizada em abas temáticas com KPIs ao vivo. */
export function Relatorios() {
  const { clinica, cadastros } = useClinica()
  const pal = useTermos()
  const hoje = hojeYmd(clinica.timezone)

  const [periodo, setPeriodo] = useState<Periodo>('mes')
  const [de, setDe] = useState('')
  const [ate, setAte] = useState('')
  const [prof, setProf] = useState('')
  const [meses, setMeses] = useState(6)
  const [aba, setAba] = useState<Categoria>('clinica')

  const [ini, fim] = intervalo(periodo, hoje, de, ate)

  const paramsResumo = new URLSearchParams({
    de: ini,
    ate: fim,
    meses: String(meses),
    ...(prof ? { profissional: prof } : {}),
  })

  const resumoQ = useQuery({
    queryKey: ['relatorios-resumo', clinica.id, ini, fim, prof, meses],
    queryFn: () => api.get<ResumoRelatorios>(`/clinics/${clinica.id}/relatorios/resumo?${paramsResumo}`),
    placeholderData: (prev) => prev,
  })

  const urlDownload = (t: Tipo) => {
    const usaProf = !['aniversariantes', 'assistente', 'mensagens', 'conversao', 'pacientes', 'recall'].includes(t)
    const q = new URLSearchParams(
      t === 'recall'
        ? { meses: String(meses) }
        : t === 'pacientes'
          ? {}
          : { de: ini, ate: fim, ...(prof && usaProf ? { profissional: prof } : {}) },
    )
    return `/api/clinics/${clinica.id}/relatorios/${t}.xlsx?${q}`
  }

  const nomeMes = new Date(`${ini}T12:00:00`).toLocaleDateString('pt-BR', { month: 'long' })

  const catalogo: ItemRelatorio[] = [
    {
      tipo: 'producao',
      categoria: 'clinica',
      titulo: 'Produção e receita estimada',
      resumo: 'Consolidado de realizados, faltas, taxa de comparecimento e valor estimado pela tabela.',
      abas: ['Por profissional', 'Por procedimento', 'Por mês'],
      icone: TrendingUp,
    },
    {
      tipo: 'atendimentos',
      categoria: 'clinica',
      titulo: `${pal.Atendimentos} detalhados do período`,
      resumo: `Lista linha a linha com data, ${pal.cliente}, procedimento, quem marcou, situação e valor.`,
      abas: ['Atendimentos'],
      icone: FileSpreadsheet,
    },
    {
      tipo: 'convenios',
      categoria: 'clinica',
      titulo: 'Convênios x Particular',
      resumo: `Comparativo de volume, presença e produção estimada por modalidade/plano, além da base por convênio.`,
      abas: ['Por convênio', 'Pacientes'],
      icone: ShieldCheck,
    },
    {
      tipo: 'tratamentos',
      categoria: 'clinica',
      titulo: 'Tratamentos em acompanhamento',
      resumo: 'Andamento de sessões feitas vs previstas, itens aguardando protético/exame e tratamentos interrompidos.',
      abas: ['Tratamentos', 'Por situação'],
      icone: Activity,
    },
    {
      tipo: 'recall',
      categoria: 'retencao',
      titulo: `${pal.Clientes} para chamar de volta (Recall)`,
      resumo: `Quem não realiza ${pal.atendimento} há ${meses} meses ou mais e está sem próximo horário marcado.`,
      abas: ['Chamar de volta'],
      icone: UserRoundSearch,
    },
    {
      tipo: 'faltas',
      categoria: 'retencao',
      titulo: 'Análise de faltas e cancelamentos',
      resumo: 'Identifica dias da semana e horários mais críticos, além dos contatos com faltas recorrentes.',
      abas: ['Lista', 'Por dia da semana', 'Por horário', 'Quem mais falta'],
      icone: CalendarX,
    },
    {
      tipo: 'aniversariantes',
      categoria: 'retencao',
      titulo: `Aniversariantes de ${nomeMes}`,
      resumo: `Lista ordenada por dia do mês com idade, telefone, última visita e preferência de disparos.`,
      abas: ['Aniversariantes'],
      icone: Cake,
    },
    {
      tipo: 'conversao',
      categoria: 'comercial',
      titulo: 'Funil comercial e origem de contatos',
      resumo: 'Conversão de novos contatos (WhatsApp, Site/Widget e Manual) em agendamentos e comparecimentos.',
      abas: ['Por origem', 'Contatos do período'],
      icone: UserPlus,
    },
    {
      tipo: 'pacientes',
      categoria: 'comercial',
      titulo: `Base completa de ${pal.clientes}`,
      resumo: 'Cadastro geral com origem, primeira/última/próxima visita, total realizado e profissional de referência.',
      abas: ['Pacientes'],
      icone: Contact,
    },
    {
      tipo: 'assistente',
      categoria: 'automacao',
      titulo: `Desempenho da ${clinica.nome_assistente} e IA`,
      resumo: 'Volume de conversas, tempo médio de resposta, repasses à equipe, marcações por canal e custo em US$.',
      abas: ['Resumo', 'Por dia'],
      icone: Bot,
    },
    {
      tipo: 'mensagens',
      categoria: 'automacao',
      titulo: 'Comunicação automática e campanhas',
      resumo: 'Taxa de entrega/leitura de confirmações, lembretes, pós-consulta, retornos e campanhas disparadas.',
      abas: ['Disparos por tipo', 'Campanhas'],
      icone: Send,
    },
  ]

  const abasCategorias: { id: Categoria; rotulo: string; qtd: number }[] = [
    { id: 'clinica', rotulo: 'Clínica e Produção', qtd: 4 },
    { id: 'retencao', rotulo: 'Agenda e Retenção', qtd: 3 },
    { id: 'comercial', rotulo: `Comercial e ${pal.Clientes}`, qtd: 2 },
    { id: 'automacao', rotulo: 'IA e Comunicação', qtd: 2 },
  ]

  const visiveis = catalogo.filter((item) => item.categoria === aba)
  const r = resumoQ.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <PageHeader titulo="Relatórios" subtitulo="Visão executiva do período e exportações organizadas em Excel." />

        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Período" className="inline-flex rounded-xl border border-line bg-surface p-1">
            {PERIODOS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPeriodo(p.id)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  periodo === p.id ? 'bg-primary text-primary-contrast shadow-sm' : 'text-muted hover:text-text'
                }`}
              >
                {p.rotulo}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5 rounded-xl border border-line bg-surface px-2.5 py-1">
            <Filter className="size-3.5 text-muted" />
            <Seletor
              aria-label={pal.Profissional}
              value={prof}
              onChange={(e) => setProf(e.target.value)}
              className="!border-0 !bg-transparent !py-1 !pl-1 !pr-6 text-xs font-medium"
            >
              <option value="">Todos os {pal.profissionais}</option>
              {cadastros.profissionais.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </Seletor>
          </div>
        </div>
      </div>

      {periodo === 'outro' && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-surface px-4 py-3 text-sm">
          <span className="text-xs font-medium text-muted">Intervalo personalizado:</span>
          <Entrada type="date" aria-label="De" value={de || ini} max={ate || hoje} onChange={(e) => setDe(e.target.value)} className="w-auto !py-1.5 text-xs" />
          <span className="text-xs text-muted">até</span>
          <Entrada type="date" aria-label="Até" value={ate || fim} min={de} onChange={(e) => setAte(e.target.value)} className="w-auto !py-1.5 text-xs" />
        </div>
      )}

      {/* Resumo executivo ao vivo */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <CartaoKpi
          rotulo={`${pal.Atendimentos} realizados`}
          valor={r ? String(r.realizadas) : '—'}
          detalhe={
            r
              ? r.taxa_comparecimento_pct !== null
                ? `${r.taxa_comparecimento_pct}% de presença · ${r.faltas} falta(s)`
                : `${r.agendadas_confirmadas} agendad${pal.o}(s)`
              : 'Carregando…'
          }
        />
        <CartaoKpi
          rotulo="Produção estimada"
          valor={r ? moeda(r.receita_estimada_reais) : '—'}
          detalhe="Pela tabela de procedimentos realizados"
        />
        <CartaoKpi
          rotulo={`Novos ${pal.clientes}`}
          valor={r ? String(r.novos_pacientes) : '—'}
          detalhe={r ? `${r.convertidos_no_periodo} já agendaram consulta` : 'No período selecionado'}
        />
        <CartaoKpi
          rotulo="Retenção e tratamentos"
          valor={r ? `${r.recall_pendentes} em recall` : '—'}
          detalhe={
            r
              ? `${r.tratamentos_ativos} trat. ativos${r.tratamentos_aguardando ? ` · ${r.tratamentos_aguardando} aguardando` : ''}`
              : 'Acompanhamento contínuo'
          }
        />
      </div>

      {/* Abas enxutas de relatórios */}
      <div className="space-y-3">
        <div role="tablist" aria-label="Categorias de relatórios" className="flex flex-wrap gap-2">
          {abasCategorias.map((c) => (
            <button
              key={c.id}
              type="button"
              role="tab"
              aria-selected={aba === c.id}
              onClick={() => setAba(c.id)}
              className={`inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-medium transition ${
                aba === c.id ? 'bg-primary text-primary-contrast' : 'bg-surface text-muted hover:text-text'
              }`}
            >
              <span>{c.rotulo}</span>
              <span className={`rounded-full px-1.5 py-0.5 text-[11px] ${aba === c.id ? 'bg-white/20 text-primary-contrast' : 'bg-surface-muted text-muted'}`}>
                {c.qtd}
              </span>
            </button>
          ))}
        </div>

        <Secao className="!p-0 overflow-hidden">
          <ul className="divide-y divide-line">
            {visiveis.map(({ tipo, titulo, resumo, abas, icone: Icone }) => (
              <li key={tipo} className="flex flex-col justify-between gap-4 p-5 transition hover:bg-surface-muted/35 sm:flex-row sm:items-center">
                <div className="flex items-start gap-3.5 min-w-0">
                  <div className="mt-0.5 grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary">
                    <Icone className="size-5" />
                  </div>
                  <div className="min-w-0 space-y-1">
                    <h3 className="font-semibold text-text leading-snug">{titulo}</h3>
                    <p className="text-sm text-muted max-w-2xl">{resumo}</p>
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] font-medium text-muted">Planilhas:</span>
                      {abas.map((nomeAba) => (
                        <span key={nomeAba} className="rounded-md border border-line bg-surface-muted/70 px-2 py-0.5 text-[11px] text-muted">
                          {nomeAba}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2.5 sm:justify-end">
                  {tipo === 'recall' && (
                    <label className="flex items-center gap-1.5 text-xs text-muted">
                      <span>Sem vir há</span>
                      <Seletor value={meses} onChange={(e) => setMeses(Number(e.target.value))} className="!py-1.5 !px-2.5 text-xs">
                        {[3, 4, 6, 9, 12, 18, 24].map((m) => (
                          <option key={m} value={m}>{m} meses</option>
                        ))}
                      </Seletor>
                    </label>
                  )}
                  <a
                    href={urlDownload(tipo)}
                    download
                    className="inline-flex items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2 text-sm font-medium text-text shadow-xs transition hover:border-primary hover:bg-primary hover:text-primary-contrast"
                  >
                    <Download className="size-4" /> Baixar Excel
                  </a>
                </div>
              </li>
            ))}
          </ul>
        </Secao>
      </div>

      <p className="text-xs text-muted">
        Os arquivos Excel trazem dados cadastrais dos {pal.clientes}: armazene com cuidado. Cada exportação fica registrada para auditoria.
      </p>
    </div>
  )
}

function CartaoKpi({ rotulo, valor, detalhe }: { rotulo: string; valor: string; detalhe: string }) {
  return (
    <div className="rounded-2xl border border-line bg-surface px-4 py-3.5">
      <div className="text-xs font-medium text-muted">{rotulo}</div>
      <div className="mt-1 text-2xl font-bold tracking-tight text-text tabular-nums">{valor}</div>
      <div className="mt-0.5 truncate text-xs text-muted">{detalhe}</div>
    </div>
  )
}
