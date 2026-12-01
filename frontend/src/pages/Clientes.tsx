import { useEffect, useState, type FormEvent } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BotOff, CalendarClock, FolderOpen, NotebookPen, Pencil, Search, Stethoscope, Users } from 'lucide-react'
import { api, type ConveniosClinica, type Etapa, type Paciente } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { dataCurta, telefone } from '../lib/formato'
import { useAviso } from '../components/Aviso'
import { PageHeader } from '../components/PageHeader'
import { Botao, Campo, Entrada, Modal, Selo, Seletor, Vazio, type CorSelo } from '../components/ui'
import { PainelTratamentos, Tags } from '../components/Tratamentos'
import { useTermos } from '../lib/termos'
import { EnviarImagem, Retrato } from '../components/Imagem'
import { ModalObservacoes } from '../components/ModalObservacoes'
import { ModalRetorno } from '../components/ModalRetorno'
import { AcoesArquivo } from '../components/ArquivarContato'
import { useCelular } from '../lib/celular'

const ETAPA: Record<Etapa, [string, CorSelo]> = {
  novo_contato: ['Novo contato', 'rosa'],
  agendado: ['Agendado', 'verde'],
  confirmado: ['Confirmado', 'verde'],
  cancelado: ['Cancelado', 'vermelho'],
}

/** Botão de ação da linha: área de toque de 36 px, contorno suave, destaque ao passar o mouse e foco visível. */
const ACAO = 'inline-grid size-9 place-items-center rounded-xl border border-line bg-surface text-muted shadow-sm transition '
  + 'hover:border-primary hover:bg-primary-soft hover:text-primary focus-visible:outline-2 focus-visible:outline-primary'

export function Clientes() {
  const { clinica } = useClinica()
  const pal = useTermos()
  const aviso = useAviso()
  const qc = useQueryClient()
  const tz = clinica.timezone
  const [busca, setBusca] = useState('')
  const [termo, setTermo] = useState('')
  const [editando, setEditando] = useState<Paciente | null>(null)
  const [notas, setNotas] = useState<Paciente | null>(null)
  const [tratando, setTratando] = useState<Paciente | null>(null)
  const [retorno, setRetorno] = useState<Paciente | null>(null)
  const [bloqueandoNovo, setBloqueandoNovo] = useState(false)
  const [tag, setTag] = useState('') // filtro por tag automática (D90)

  useEffect(() => {
    const t = setTimeout(() => setTermo(busca.trim()), 300)
    return () => clearTimeout(t)
  }, [busca])

  const [arquivados, setArquivados] = useState(false) // Etapa 29 (D112)
  const [soBlacklist, setSoBlacklist] = useState(false) // Issue #4: blacklist da IA
  const q = useQuery({
    queryKey: ['pacientes', clinica.id, termo, arquivados, soBlacklist],
    queryFn: () => {
      const qs = new URLSearchParams()
      if (termo) qs.set('busca', termo)
      if (arquivados) qs.set('arquivados', 'true')
      if (soBlacklist) qs.set('blacklist', 'true')
      return api.get<Paciente[]>(`/clinics/${clinica.id}/patients${qs.size ? `?${qs}` : ''}`)
    },
    placeholderData: keepPreviousData,
  })
  const alternarBlacklist = useMutation({
    mutationFn: (p: Paciente) => api.patch(`/clinics/${clinica.id}/patients/${p.id}`, { ia_bloqueada: !p.ia_bloqueada }),
    onSuccess: (_, p) => {
      ;['pacientes', 'kanban', 'dashboard', 'notificacoes', 'chat'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      const nome = p.name ?? telefone(p.phone)
      aviso.ok(!p.ia_bloqueada
        ? `${nome} adicionado à blacklist da IA: ${clinica.nome_assistente} não vai responder.`
        : `${nome} removido da blacklist da IA.`)
    },
    onError: aviso.erro,
  })
  const lista = (q.data ?? []).filter((p) => !tag || p.tags.some((t) => t.codigo === tag))
  const celular = useCelular()

  if (celular) {
    return (
      <>
        <ClientesCelular
          lista={lista}
          carregando={q.isLoading}
          busca={busca}
          onBusca={setBusca}
          soBlacklist={soBlacklist}
          onSoBlacklist={setSoBlacklist}
          onAlternarBlacklist={(p) => alternarBlacklist.mutate(p)}
          alternando={alternarBlacklist.isPending}
          onNovoBloqueio={() => setBloqueandoNovo(true)}
          onRetorno={setRetorno}
        />
        <ModalBloquearNumero aberto={bloqueandoNovo} onFechar={() => setBloqueandoNovo(false)} />
        <ModalRetorno paciente={retorno} onFechar={() => setRetorno(null)} />
      </>
    )
  }

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader titulo="Leads / Clientes" subtitulo={`${pal.Clientes} e contatos`} />
        <Botao variante="secundario" onClick={() => setBloqueandoNovo(true)}>
          <BotOff className="size-4" />Bloquear número na IA
        </Botao>
      </div>
      <div className="rounded-3xl bg-surface p-5">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative w-full max-w-sm">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
            <Entrada className="w-full pl-9" placeholder="Buscar por nome ou telefone" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          <Seletor value={tag} onChange={(e) => setTag(e.target.value)} className="!w-auto" aria-label="Filtrar por tag">
            <option value="">Todas as tags</option>
            <option value="novo">Novos</option>
            <option value="recorrente">Recorrentes</option>
            <option value="em_tratamento">Em tratamento</option>
            <option value="aguardando">Aguardando</option>
            <option value="a_definir">Convênio a definir</option>
          </Seletor>
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" checked={soBlacklist} onChange={(e) => setSoBlacklist(e.target.checked)} className="size-4 accent-[var(--primary)]" />
            Só blacklist da IA
          </label>
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" checked={arquivados} onChange={(e) => setArquivados(e.target.checked)} className="size-4 accent-[var(--primary)]" />
            Ver só arquivados
          </label>
        </div>
        {q.isError && !lista.length ? (
          <div className="flex flex-col items-center gap-3 py-10 text-center text-sm text-muted">
            <p>Não foi possível carregar os {pal.clientes} agora.</p>
            <Botao variante="secundario" onClick={() => q.refetch()}>Tentar novamente</Botao>
          </div>
        ) : !lista.length ? (
          <Vazio icone={<Users className="size-8" />} texto={q.isLoading ? 'Carregando…' : `Nenhum ${pal.cliente} encontrado.`} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-muted">
                <tr className="border-b border-line">
                  <th className="py-2 pr-4 font-medium">Nome</th>
                  <th className="py-2 pr-4 font-medium">Telefone</th>
                  <th className="py-2 pr-4 font-medium">Etapa</th>
                  <th className="py-2 pr-4 font-medium">Nascimento</th>
                  <th className="py-2 pr-4 font-medium">Próxim{pal.o} {pal.atendimento}</th>
                  <th className="py-2 pr-4 font-medium">{pal.Profissional} de referência</th>
                  <th className="py-2 pr-4 font-medium">Origem</th>
                  <th />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {lista.map((p) => {
                  const [rot, cor] = ETAPA[p.crm_stage]
                  return (
                    <tr key={p.id}>
                      <td className="py-2.5 pr-4 font-medium">
                        <span className="flex items-center gap-3">
                          <Retrato nome={p.name} src={p.foto_versao ? `/api/clinics/${clinica.id}/patients/${p.id}/foto?v=${p.foto_versao}` : null} />
                          <span className="min-w-0">
                            {p.name ?? <span className="text-muted">sem nome</span>}
                            <div className="mt-1 flex flex-wrap items-center gap-1">
                              {p.ia_bloqueada && <Selo cor="vermelho"><BotOff className="size-3" />Blacklist da IA</Selo>}
                              <Tags tags={p.tags} />
                            </div>
                          </span>
                        </span>
                      </td>
                      <td className="py-2.5 pr-4">{telefone(p.phone)}</td>
                      <td className="py-2.5 pr-4"><Selo cor={cor}>{rot}</Selo></td>
                      <td className="py-2.5 pr-4">{p.birth_date ? p.birth_date.split('-').reverse().join('/') : '—'}</td>
                      <td className="py-2.5 pr-4">{p.proxima_consulta ? dataCurta(p.proxima_consulta, tz) : '—'}</td>
                      <td className="py-2.5 pr-4">{p.dentista_referencia ?? '—'}</td>
                      <td className="py-2.5 pr-4 capitalize">{p.origin}</td>
                      <td className="whitespace-nowrap py-2.5 pl-4 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {p.drive_url && (
                            <a href={p.drive_url} target="_blank" rel="noopener noreferrer" title="Abrir pasta no Google Drive"
                              aria-label={`Abrir pasta no Drive de ${p.name ?? ''}`} className={ACAO}>
                              <FolderOpen className="size-[18px]" strokeWidth={1.75} />
                            </a>
                          )}
                          <button type="button" title={p.notas ? `Observações (${p.notas})` : 'Observações'} aria-label={`Observações de ${p.name ?? ''}`}
                            onClick={() => setNotas(p)} className={`relative ${ACAO}`}>
                            <NotebookPen className="size-[18px]" strokeWidth={1.75} />
                            {p.notas > 0 && (
                              <span className="absolute -right-1.5 -top-1.5 grid min-w-5 place-items-center rounded-full bg-primary px-1 text-[11px] font-semibold leading-5 text-primary-contrast ring-2 ring-surface">
                                {p.notas}
                              </span>
                            )}
                          </button>
                          <button type="button" title="Tratamentos" aria-label={`Tratamentos de ${p.name ?? ''}`}
                            onClick={() => setTratando(p)} className={ACAO}>
                            <Stethoscope className="size-[18px]" strokeWidth={1.75} />
                          </button>
                          <button
                            type="button"
                            title={p.retorno_vencido ? 'Passou de 6 meses — ver datas e chamar para voltar' : 'Datas e retorno de 6 meses'}
                            aria-label={`Datas e retorno de 6 meses de ${p.name ?? telefone(p.phone)}`}
                            onClick={() => setRetorno(p)}
                            className={`relative ${p.retorno_vencido
                              ? `${ACAO} !border-[#9a6a0c]/40 !bg-[#fcf1dc] !text-[#9a6a0c] dark:!bg-[#43341a] dark:!text-[#f0c86e]`
                              : ACAO}`}
                          >
                            <CalendarClock className="size-[18px]" strokeWidth={1.75} />
                            {p.retorno_vencido && (
                              <span className="absolute -right-1 -top-1 size-2.5 rounded-full bg-amber-500 ring-2 ring-surface" aria-hidden />
                            )}
                          </button>
                          <button
                            type="button"
                            disabled={alternarBlacklist.isPending}
                            title={p.ia_bloqueada ? 'Remover da blacklist da IA' : `Colocar na blacklist da IA (${clinica.nome_assistente} não responde)`}
                            aria-label={p.ia_bloqueada ? `Remover ${p.name ?? telefone(p.phone)} da blacklist da IA` : `Colocar ${p.name ?? telefone(p.phone)} na blacklist da IA`}
                            aria-pressed={p.ia_bloqueada}
                            onClick={() => alternarBlacklist.mutate(p)}
                            className={p.ia_bloqueada
                              ? `${ACAO} !border-[#c0362e]/40 !bg-[#fce8e6] !text-[#c0362e] dark:!bg-[#4a2220] dark:!text-[#f3a29b]`
                              : ACAO}
                          >
                            <BotOff className="size-[18px]" strokeWidth={1.75} />
                          </button>
                          <button type="button" title="Editar cadastro" aria-label={`Editar ${p.name ?? ''}`} onClick={() => setEditando(p)} className={ACAO}>
                            <Pencil className="size-[18px]" strokeWidth={1.75} />
                          </button>
                          <AcoesArquivo contato={p} arquivado={!!p.arquivado_em} temConsultas={p.tem_consultas} compacto />

                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <ModalEditar paciente={editando} onFechar={() => setEditando(null)} />
      <ModalBloquearNumero aberto={bloqueandoNovo} onFechar={() => setBloqueandoNovo(false)} />
      <ModalRetorno paciente={retorno} onFechar={() => setRetorno(null)} />
      <ModalObservacoes paciente={notas} onFechar={() => setNotas(null)} />
      <Modal titulo={`Tratamentos · ${tratando?.name ?? ''}`} aberto={!!tratando} onFechar={() => setTratando(null)} largura="max-w-2xl">
        {tratando && <PainelTratamentos pacienteId={tratando.id} />}
      </Modal>
    </>
  )
}

function ModalEditar({ paciente, onFechar }: { paciente: Paciente | null; onFechar: () => void }) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const aviso = useAviso()
  const [nome, setNome] = useState('')
  const [nasc, setNasc] = useState('')
  const [foto, setFoto] = useState<number | null>(null)
  // Etapa 22 (D94/D132): '' = não informado · 'particular' · 'a_definir' · 'convenio' (sem lista) · id de um convênio da lista
  const [conv, setConv] = useState('')
  const [iaBloqueada, setIaBloqueada] = useState(false)
  const qc = useQueryClient()
  const lista = useQuery({
    queryKey: ['config', 'convenios', clinica.id],
    queryFn: () => api.get<ConveniosClinica>(`/clinics/${clinica.id}/config/convenios`),
    enabled: !!paciente,
  })
  useEffect(() => {
    setNome(paciente?.name ?? '')
    setNasc(paciente?.birth_date ?? '')
    setFoto(paciente?.foto_versao ?? null)
    setConv(paciente?.insurance_id ?? paciente?.convenio ?? '')
    setIaBloqueada(!!paciente?.ia_bloqueada)
  }, [paciente])
  const urlFoto = `/clinics/${clinica.id}/patients/${paciente?.id}/foto`
  const mudarFoto = useMutation({
    mutationFn: (f: File | null) => (f ? api.put<{ foto_versao: number | null }>(urlFoto, f) : api.delete<{ foto_versao: null }>(urlFoto)),
    onSuccess: (r, f) => {
      aviso.ok(f ? 'Foto atualizada.' : 'Foto removida.')
      setFoto(r.foto_versao)
      qc.invalidateQueries({ queryKey: ['pacientes'] })
      qc.invalidateQueries({ queryKey: ['kanban'] })
    },
    onError: aviso.erro,
  })

  const salvar = useMutation({
    mutationFn: () => api.patch(`/clinics/${clinica.id}/patients/${paciente!.id}`, {
      name: nome || null, birth_date: nasc || null,
      convenio: conv === '' ? null : conv === 'particular' ? 'particular' : conv === 'a_definir' ? 'a_definir' : 'convenio',
      insurance_id: conv && !['particular', 'convenio', 'a_definir'].includes(conv) ? conv : null,
      ia_bloqueada: iaBloqueada,
    }),
    onSuccess: () => {
      ;['pacientes', 'kanban', 'dashboard', 'notificacoes', 'chat'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      aviso.ok(`${pal.Cliente} atualizado`)
      onFechar()
    },
    onError: aviso.erro,
  })

  return (
    <Modal titulo={`Editar ${pal.cliente}`} aberto={!!paciente} onFechar={onFechar}>
      <div className="space-y-4">
        <div className="flex items-center gap-4">
          <Retrato tamanho="size-16" nome={nome || paciente?.name} src={foto ? `/api${urlFoto}?v=${foto}` : null} />
          <div className="space-y-1">
            <EnviarImagem tem={!!foto} enviando={mudarFoto.isPending} rotulo="Enviar foto"
              onArquivo={(f) => mudarFoto.mutate(f)} onRemover={() => mudarFoto.mutate(null)} onProblema={aviso.erro} />
            <p className="text-xs text-muted">PNG, JPG ou WebP até 512 KB.</p>
          </div>
        </div>
        <p className="text-sm text-muted">Telefone: {paciente && telefone(paciente.phone)} (é a chave do {pal.cliente} e não muda)</p>
        <Campo rotulo="Nome completo"><Entrada value={nome} onChange={(e) => setNome(e.target.value)} /></Campo>
        <Campo rotulo="Data de nascimento" ajuda="Usada na mensagem de aniversário"><Entrada type="date" value={nasc} onChange={(e) => setNasc(e.target.value)} /></Campo>
        <Campo rotulo="Convênio" ajuda="A assistente pergunta só no primeiro contato; aqui a recepção pode corrigir.">
          <Seletor value={conv} onChange={(e) => setConv(e.target.value)}>
            <option value="">Não informado</option>
            <option value="a_definir">A definir</option>
            <option value="particular">Particular</option>
            {(lista.data?.convenios ?? []).filter((c) => c.active || c.id === conv).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            {(!(lista.data?.convenios ?? []).some((c) => c.active) || conv === 'convenio') && <option value="convenio">Convênio</option>}
          </Seletor>
        </Campo>
        <label className="flex items-start gap-2.5 rounded-2xl border border-line p-3 text-sm">
          <input type="checkbox" checked={iaBloqueada} onChange={(e) => setIaBloqueada(e.target.checked)} className="mt-0.5 size-4 accent-[var(--primary)]" />
          <span>
            <b className="block">Blacklist da IA ({clinica.nome_assistente} não responde)</b>
            <span className="mt-0.5 block text-xs text-muted">
              Ideal para fornecedores e contatos internos: as mensagens chegam normalmente para a equipe com notificação, sem resposta automática.
            </span>
          </span>
        </label>
      </div>
      <div className="mt-6 flex justify-end gap-2">
        <Botao variante="fantasma" onClick={onFechar}>Cancelar</Botao>
        <Botao disabled={salvar.isPending} onClick={() => salvar.mutate()}>Salvar</Botao>
      </div>
    </Modal>
  )
}

/** Issue #4: adicionar qualquer número à blacklist da IA, mesmo antes de ele mandar a primeira mensagem. */
function ModalBloquearNumero({ aberto, onFechar }: { aberto: boolean; onFechar: () => void }) {
  const { clinica } = useClinica()
  const aviso = useAviso()
  const qc = useQueryClient()
  const [tel, setTel] = useState('')
  const [nome, setNome] = useState('')
  const fechar = () => { setTel(''); setNome(''); onFechar() }
  const salvar = useMutation({
    mutationFn: () => api.post(`/clinics/${clinica.id}/patients/blacklist`, {
      telefone: tel.trim(),
      nome: nome.trim() || null,
    }),
    onSuccess: () => {
      ;['pacientes', 'kanban', 'dashboard', 'notificacoes', 'chat'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      aviso.ok(`Número adicionado à blacklist da IA. ${clinica.nome_assistente} não vai responder a este contato.`)
      fechar()
    },
    onError: aviso.erro,
  })
  function enviar(e: FormEvent) {
    e.preventDefault()
    if (tel.trim()) salvar.mutate()
  }
  return (
    <Modal titulo="Bloquear número na IA" aberto={aberto} onFechar={fechar}>
      <form onSubmit={enviar} className="space-y-4">
        <p className="text-sm text-muted">
          A assistente {clinica.nome_assistente} nunca responde automaticamente a contatos da blacklist.
          Quando esse número escrever, a mensagem chega normalmente com notificação para a equipe.
        </p>
        <Campo rotulo="Telefone (com DDD)" ajuda="Ex.: (16) 99112-4578">
          <Entrada value={tel} onChange={(e) => setTel(e.target.value)} placeholder="(16) 99112-4578" required autoFocus />
        </Campo>
        <Campo rotulo="Nome ou identificação (opcional)" ajuda="Ex.: Fornecedor Dental">
          <Entrada value={nome} onChange={(e) => setNome(e.target.value)} placeholder="Fornecedor" />
        </Campo>
        <div className="mt-6 flex justify-end gap-2">
          <Botao variante="fantasma" onClick={fechar}>Cancelar</Botao>
          <Botao type="submit" disabled={!tel.trim() || salvar.isPending}>
            <BotOff className="size-4" />{salvar.isPending ? 'Salvando…' : 'Colocar na blacklist'}
          </Botao>
        </div>
      </form>
    </Modal>
  )
}

/** Etapa 33: Clientes no celular — nome, telefone, blacklist da IA e botão para registrar comentário. */
function ClientesCelular({
  lista, carregando, busca, onBusca, soBlacklist, onSoBlacklist, onAlternarBlacklist, alternando, onNovoBloqueio, onRetorno,
}: {
  lista: Paciente[]
  carregando: boolean
  busca: string
  onBusca: (v: string) => void
  soBlacklist: boolean
  onSoBlacklist: (v: boolean) => void
  onAlternarBlacklist: (p: Paciente) => void
  alternando: boolean
  onNovoBloqueio: () => void
  onRetorno: (p: Paciente) => void
}) {
  const pal = useTermos()
  const [comentando, setComentando] = useState<Paciente | null>(null)
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h1 className="text-2xl font-bold tracking-tight">{pal.Clientes}</h1>
        <Botao variante="secundario" onClick={onNovoBloqueio} className="!px-3 !py-1.5 text-xs">
          <BotOff className="size-3.5" />Bloquear IA
        </Botao>
      </div>
      <div className="relative">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <Entrada className="w-full pl-9" placeholder="Buscar por nome ou telefone" value={busca} onChange={(e) => onBusca(e.target.value)} />
      </div>
      <label className="flex items-center gap-2 text-sm text-muted">
        <input type="checkbox" checked={soBlacklist} onChange={(e) => onSoBlacklist(e.target.checked)} className="size-4 accent-[var(--primary)]" />
        Só blacklist da IA
      </label>
      {!lista.length && <Vazio icone={<Users className="size-8" />} texto={carregando ? 'Carregando…' : `Nenhum ${pal.cliente} encontrado.`} />}
      <ul className="flex flex-col divide-y divide-line rounded-2xl bg-surface">
        {lista.map((p) => (
          <li key={p.id} className="flex items-center gap-2 px-4 py-3">
            <div className="min-w-0 flex-1">
              <div className={`truncate font-medium ${p.name ? '' : 'text-muted'}`}>{p.name ?? 'Sem nome'}</div>
              <div className="text-sm text-muted">{telefone(p.phone)}</div>
              {p.ia_bloqueada && <Selo cor="vermelho" className="mt-1"><BotOff className="size-3" />Blacklist da IA</Selo>}
            </div>
            <button
              type="button"
              onClick={() => onRetorno(p)}
              aria-label={`Datas e retorno de 6 meses de ${p.name ?? telefone(p.phone)}`}
              className={`relative grid size-9 shrink-0 place-items-center rounded-xl border ${
                p.retorno_vencido
                  ? 'border-[#9a6a0c]/40 bg-[#fcf1dc] text-[#9a6a0c] dark:bg-[#43341a] dark:text-[#f0c86e]'
                  : 'border-line text-muted active:bg-surface-muted'
              }`}
            >
              <CalendarClock className="size-4" />
              {p.retorno_vencido && (
                <span className="absolute -right-1 -top-1 size-2 rounded-full bg-amber-500 ring-2 ring-surface" aria-hidden />
              )}
            </button>
            <button
              type="button"
              disabled={alternando}
              onClick={() => onAlternarBlacklist(p)}
              aria-label={p.ia_bloqueada ? `Remover ${p.name ?? telefone(p.phone)} da blacklist da IA` : `Colocar ${p.name ?? telefone(p.phone)} na blacklist da IA`}
              aria-pressed={p.ia_bloqueada}
              className={`grid size-9 shrink-0 place-items-center rounded-xl border ${
                p.ia_bloqueada
                  ? 'border-[#c0362e]/40 bg-[#fce8e6] text-[#c0362e] dark:bg-[#4a2220] dark:text-[#f3a29b]'
                  : 'border-line text-muted active:bg-surface-muted'
              }`}
            >
              <BotOff className="size-4" />
            </button>
            <button type="button" onClick={() => setComentando(p)}
              className="flex shrink-0 items-center gap-1.5 rounded-xl border border-line px-3 py-2 text-sm text-primary active:bg-primary-soft">
              <NotebookPen className="size-4" />Comentar
            </button>
          </li>
        ))}
      </ul>
      <ModalComentario paciente={comentando} onFechar={() => setComentando(null)} />
    </div>
  )
}

/** Só registra um comentário novo (vai para as observações do contato); ver e editar o histórico fica no computador. */
function ModalComentario({ paciente, onFechar }: { paciente: Paciente | null; onFechar: () => void }) {
  const { clinica } = useClinica()
  const aviso = useAviso()
  const qc = useQueryClient()
  const [texto, setTexto] = useState('')
  const fechar = () => { setTexto(''); onFechar() }
  const salvar = useMutation({
    mutationFn: () => api.post(`/clinics/${clinica.id}/patients/${paciente!.id}/observacoes`, { texto: texto.trim() }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['observacoes', paciente?.id] })
      qc.invalidateQueries({ queryKey: ['pacientes'] })
      aviso.ok('Comentário salvo.')
      fechar()
    },
    onError: aviso.erro,
  })
  return (
    <Modal titulo={`Comentário · ${paciente?.name ?? (paciente ? telefone(paciente.phone) : '')}`} aberto={!!paciente} onFechar={fechar}>
      <form onSubmit={(e) => { e.preventDefault(); if (texto.trim()) salvar.mutate() }} className="flex flex-col gap-3">
        <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={5} autoFocus maxLength={5000}
          placeholder="Escreva o comentário…"
          className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-base outline-none focus:border-primary" />
        <Botao type="submit" disabled={!texto.trim() || salvar.isPending}>{salvar.isPending ? 'Salvando…' : 'Salvar comentário'}</Botao>
      </form>
    </Modal>
  )
}
