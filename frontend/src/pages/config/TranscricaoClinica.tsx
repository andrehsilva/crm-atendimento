import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Mic, XCircle } from 'lucide-react'
import { useAviso } from '../../components/Aviso'
import { Botao, Campo, Entrada, Secao, Seletor, Selo } from '../../components/ui'
import { api, type ProvedorTranscricao, type TesteIa, type TranscricaoClinica as Estado } from '../../lib/api'
import { useClinica } from '../../lib/clinica'

/** Issue #7: ativação e configuração de transcrição de áudio do WhatsApp por clínica. */
export function TranscricaoClinica({ podeEditar }: { podeEditar: boolean }) {
  const { clinica } = useClinica()
  const aviso = useAviso()
  const qc = useQueryClient()
  const url = `/clinics/${clinica.id}/config/transcricao`
  const q = useQuery({ queryKey: ['config', 'transcricao', clinica.id], queryFn: () => api.get<Estado>(url) })

  const [aceitarAudio, setAceitarAudio] = useState(true)
  const [reaproveitarIa, setReaproveitarIa] = useState(true)
  const [provedor, setProvedor] = useState<ProvedorTranscricao>('groq')
  const [modelo, setModelo] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [chave, setChave] = useState('')
  const [teste, setTeste] = useState<TesteIa | null>(null)
  const [confirmarApagar, setConfirmarApagar] = useState(false)

  useEffect(() => {
    if (!q.data) return
    setAceitarAudio(q.data.aceitar_audio)
    setReaproveitarIa(q.data.reaproveitar_ia)
    setProvedor(q.data.provedor)
    setModelo(q.data.modelo)
    setBaseUrl(q.data.base_url)
  }, [q.data])

  const depois = (e: Estado) => {
    qc.setQueryData(['config', 'transcricao', clinica.id], e)
    qc.invalidateQueries({ queryKey: ['config', 'assistente', clinica.id] })
    setChave('')
    setTeste(null)
  }

  const salvar = useMutation({
    mutationFn: () =>
      api.put<Estado>(url, {
        aceitar_audio: aceitarAudio,
        reaproveitar_ia: reaproveitarIa,
        provedor,
        modelo: modelo.trim() || null,
        base_url: provedor === 'outro' ? baseUrl.trim() || null : null,
        chave: chave.trim() || null,
      }),
    onSuccess: (e) => {
      depois(e)
      aviso.ok('Transcrição de áudio salva.')
    },
    onError: aviso.erro,
  })

  const apagar = useMutation({
    mutationFn: () => api.delete<Estado>(`${url}/chave`),
    onSuccess: (e) => {
      depois(e)
      setConfirmarApagar(false)
      aviso.ok('Chave própria de transcrição removida.')
    },
    onError: aviso.erro,
  })

  const testar = useMutation({
    mutationFn: () =>
      api.post<TesteIa>(`${url}/testar`, {
        provedor,
        modelo: modelo.trim() || null,
        base_url: provedor === 'outro' ? baseUrl.trim() || null : null,
        chave: chave.trim() || null,
      }),
    onSuccess: setTeste,
    onError: aviso.erro,
  })

  if (!q.data) return <p className="text-sm text-muted">Carregando…</p>
  const e = q.data
  const info = e.provedores.find((p) => p.id === provedor)
  const sugeridos = info?.modelos ?? []
  const mesmaChave = e.tem_chave && !e.chave_ilegivel && e.provedor === provedor
  const temFonteSemChaveNova =
    mesmaChave || (reaproveitarIa && e.ia_openai_disponivel && !e.tem_chave) || e.plataforma_configurada
  const podeTestar = chave.trim().length >= 8 || temFonteSemChaveNova

  function trocarProvedor(novo: ProvedorTranscricao) {
    setProvedor(novo)
    const meta = e.provedores.find((p) => p.id === novo)
    if (meta) setModelo(meta.padrao)
    setTeste(null)
  }

  function enviar(ev: FormEvent) {
    ev.preventDefault()
    salvar.mutate()
  }

  return (
    <Secao titulo="Transcrição de áudio (WhatsApp)" icone={<Mic className="size-5" />} acao={<SituacaoTranscricao e={e} />}>
      {e.chave_ilegivel && (
        <p role="alert" className="mb-4 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          A chave de transcrição salva não pode mais ser lida (a chave-mestra do servidor mudou). Cole a chave novamente.
        </p>
      )}
      <form onSubmit={enviar} className="space-y-4">
        <fieldset disabled={!podeEditar} className="space-y-3">
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={aceitarAudio}
              onChange={(ev) => setAceitarAudio(ev.target.checked)}
              className="mt-0.5 size-4 accent-[var(--primary)]"
            />
            <span>
              <span className="font-medium">Ativar transcrição de áudio no WhatsApp</span>
              <span className="block text-xs text-muted">
                Áudios de até {Math.round(e.max_segundos / 60)} min viram texto automaticamente e a assistente responde normalmente.
                Quando desligada (ou sem chave), a assistente pede com gentileza para a pessoa escrever.
              </span>
            </span>
          </label>

          {aceitarAudio && e.ia_openai_disponivel && (
            <label className="flex items-start gap-3 rounded-xl border border-line bg-surface/60 px-3.5 py-2.5 text-sm">
              <input
                type="checkbox"
                checked={reaproveitarIa}
                onChange={(ev) => setReaproveitarIa(ev.target.checked)}
                className="mt-0.5 size-4 accent-[var(--primary)]"
              />
              <span>
                Usar automaticamente a chave OpenAI já cadastrada na Inteligência Artificial acima
                <span className="block text-xs text-muted">
                  {e.tem_chave
                    ? 'Você cadastrou uma chave própria abaixo, que tem prioridade. Se apagá-la, voltamos a usar a chave OpenAI da IA.'
                    : 'Pronto para usar sem colar outra chave — ou preencha abaixo se preferir usar uma chave separada (ex.: Groq).'}
                </span>
              </span>
            </label>
          )}

          {aceitarAudio && !e.ativa && !chave.trim() && (
            <p className="rounded-xl border border-amber-500/30 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
              Para a transcrição funcionar, escolha um provedor abaixo (ex.: <strong>Groq</strong> ou <strong>OpenAI</strong>) e cole a chave da API da clínica.
            </p>
          )}

          {aceitarAudio && (
            <div className="grid gap-4 pt-1 md:grid-cols-3">
              <Campo rotulo="Provedor de áudio">
                <Seletor value={provedor} onChange={(ev) => trocarProvedor(ev.target.value as ProvedorTranscricao)}>
                  {e.provedores.map((p) => (
                    <option key={p.id} value={p.id}>{p.nome}</option>
                  ))}
                </Seletor>
              </Campo>
              <Campo rotulo="Modelo de transcrição" ajuda="Escolha da lista ou digite o modelo do provedor.">
                <Entrada
                  list="modelos-transcricao"
                  maxLength={120}
                  value={modelo}
                  spellCheck={false}
                  onChange={(ev) => { setModelo(ev.target.value); setTeste(null) }}
                  placeholder={info?.padrao ?? 'whisper-1'}
                />
                <datalist id="modelos-transcricao">
                  {sugeridos.map((m) => <option key={m} value={m} />)}
                </datalist>
              </Campo>
              <Campo rotulo="Chave da API (opcional se já usa OpenAI)" ajuda={info ? `Onde pegar: ${info.onde}.` : undefined}>
                <Entrada
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={400}
                  value={chave}
                  onChange={(ev) => { setChave(ev.target.value); setTeste(null) }}
                  placeholder={
                    mesmaChave
                      ? `Salva, termina em ${e.chave_final}. Vazio = manter`
                      : reaproveitarIa && e.ia_openai_disponivel && provedor === 'openai'
                        ? 'Usando chave OpenAI da IA acima'
                        : 'Cole a chave aqui'
                  }
                />
              </Campo>
              {provedor === 'outro' && (
                <div className="md:col-span-3">
                  <Campo rotulo="Endereço base da API (compatível com OpenAI /audio/transcriptions)">
                    <Entrada
                      type="url"
                      maxLength={300}
                      value={baseUrl}
                      spellCheck={false}
                      placeholder="https://api.seuprovedor.com/v1"
                      onChange={(ev) => { setBaseUrl(ev.target.value); setTeste(null) }}
                    />
                  </Campo>
                </div>
              )}
            </div>
          )}
        </fieldset>

        {teste && (
          <p role="status" className={`flex items-center gap-2 text-sm ${teste.ok ? 'text-green-700 dark:text-green-400' : 'text-red-700 dark:text-red-400'}`}>
            {teste.ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />}
            {teste.ok
              ? `Transcrição funcionando (${((teste.ms ?? 0) / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} s).`
              : teste.detalhe}
          </p>
        )}

        {podeEditar && (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <p className="max-w-xl text-xs text-muted">
              A chave fica criptografada e nunca volta para a tela. O tempo transcrito entra no relatório de Uso da IA.
            </p>
            <div className="flex flex-wrap gap-2">
              {e.tem_chave && !confirmarApagar && (
                <Botao type="button" variante="fantasma" onClick={() => setConfirmarApagar(true)}>Apagar chave</Botao>
              )}
              {aceitarAudio && (
                <Botao type="button" variante="secundario" disabled={!podeTestar || testar.isPending} onClick={() => testar.mutate()}>
                  {testar.isPending ? 'Testando…' : 'Testar áudio'}
                </Botao>
              )}
              <Botao type="submit" disabled={salvar.isPending}>
                {salvar.isPending ? 'Salvando…' : 'Salvar transcrição'}
              </Botao>
            </div>
          </div>
        )}

        {confirmarApagar && (
          <div role="alert" className="flex flex-wrap items-center gap-2 rounded-xl border border-line px-3 py-2 text-sm">
            Remover a chave própria de transcrição desta clínica?
            <span className="ml-auto flex gap-2">
              <Botao type="button" variante="fantasma" onClick={() => setConfirmarApagar(false)}>Manter</Botao>
              <Botao type="button" variante="perigo" disabled={apagar.isPending} onClick={() => apagar.mutate()}>Apagar</Botao>
            </span>
          </div>
        )}
      </form>
    </Secao>
  )
}

function SituacaoTranscricao({ e }: { e: Estado }) {
  if (!e.aceitar_audio) return <Selo cor="cinza">Desativada pela clínica</Selo>
  if (e.modo === 'chave_propria') return <Selo cor="verde">Ativa · chave própria (…{e.chave_final})</Selo>
  if (e.modo === 'ia_openai') return <Selo cor="verde">Ativa · chave OpenAI da clínica</Selo>
  if (e.modo === 'plataforma') return <Selo cor="azul">Ativa · chave da plataforma</Selo>
  return <Selo cor="ambar">Suspensa · falta chave</Selo>
}
