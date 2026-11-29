import { useEffect, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Clock, ExternalLink, Globe, Link2, MessageSquare, Monitor, RefreshCw, Smartphone } from 'lucide-react'
import { useAviso } from '../../components/Aviso'
import { Botao, Entrada, Secao, Selo } from '../../components/ui'
import { api, type InstrucoesDns, type ProfissionalCfg, type VerificacaoDns } from '../../lib/api'
import { CORES_SUGERIDAS, corValida, legivel } from '../../lib/marca'
import { FotoProfissional } from './Profissionais'
import { SiteConteudo } from './SiteConteudo'
import { useClinica } from '../../lib/clinica'

type EstadoSite = {
  template: string
  publicado: boolean
  url: string
  url_padrao: string
  dominio_proprio: string | null
  dns: InstrucoesDns
  widget_agendamento: boolean
  pode_publicar: boolean
  cores: Record<string, string | null>
  cor_clinica: string
  layouts: { id: string; nome: string; descricao: string }[]
}

/** Etapa 11A (D58, D62): o site de apresentação da clínica — layout, prévia e publicação. */
export function Site({ podeEditar }: { podeEditar: boolean }) {
  const { clinica } = useClinica()
  const aviso = useAviso()
  const qc = useQueryClient()
  const base = `/clinics/${clinica.id}/site`
  const chave = ['config', 'site', clinica.id]
  const q = useQuery({ queryKey: chave, queryFn: () => api.get<EstadoSite>(base) })
  const [layout, setLayout] = useState('classico')
  const [celular, setCelular] = useState(false)
  const [versaoPrevia, setVersaoPrevia] = useState(0) // muda depois de salvar: recarrega a prévia
  // cor em edição por layout: null = cor da clínica
  const [cores, setCores] = useState<Record<string, string | null>>({})
  useEffect(() => { if (q.data) { setLayout(q.data.template); setCores(q.data.cores) } }, [q.data])

  const salvar = useMutation({
    mutationFn: () => api.put<EstadoSite>(base, { template: layout }),
    onSuccess: (e) => { qc.setQueryData(chave, e); aviso.ok(e.publicado ? 'Layout salvo. O site já mostra o novo layout.' : 'Layout salvo.') },
    onError: aviso.erro,
  })
  const publicar = useMutation({
    mutationFn: (sim: boolean) => api.post<EstadoSite>(`${base}/publicar`, { publicado: sim }),
    onSuccess: (e) => { qc.setQueryData(chave, e); aviso.ok(e.publicado ? 'Site publicado!' : 'Site fora do ar.') },
    onError: aviso.erro,
  })

  const salvarCor = useMutation({
    mutationFn: () => api.put<EstadoSite>(`${base}/cor`, { layout, cor: cores[layout] ?? null }),
    onSuccess: (e) => { qc.setQueryData(chave, e); setCores(e.cores); aviso.ok('Cor salva.') },
    onError: aviso.erro,
  })
  const alternarWidget = useMutation({
    mutationFn: (ativo: boolean) => api.put<EstadoSite>(`${base}/widget`, { ativo }),
    onSuccess: (e) => {
      qc.setQueryData(chave, e)
      qc.invalidateQueries({ queryKey: ['config', 'site-conteudo', clinica.id] })
      setVersaoPrevia((v) => v + 1)
      aviso.ok(e.widget_agendamento ? 'Widget de agendamento ativado no site.' : 'Widget de agendamento desativado.')
    },
    onError: aviso.erro,
  })

  if (!q.data) return <p className="text-sm text-muted">Carregando…</p>
  const e = q.data
  const mudou = layout !== e.template
  const corAtual = cores[layout] ?? null
  const corMudou = (corAtual ?? null) !== (e.cores[layout] ?? null)
  const corOk = !corAtual || legivel(corAtual)
  const nomeLayout = e.layouts.find((l) => l.id === layout)?.nome ?? ''
  const previa = `/api${base}/previa?layout=${layout}&widget=${e.widget_agendamento ? '1' : '0'}${corAtual && corOk ? `&cor=${encodeURIComponent(corAtual)}` : ''}`

  return (
    <div className="grid gap-6">
      <Secao titulo="Site da clínica" icone={<Globe className="size-5" />}
        acao={e.publicado ? <Selo cor="verde">publicado</Selo> : <Selo cor="ambar">não publicado</Selo>}>
        <p className="max-w-3xl text-sm text-muted">
          Uma página de apresentação montada com os dados que a clínica já cadastrou: nome, logo, cor, sobre, procedimentos,
          equipe, horários e endereço. O botão "Agendar pelo WhatsApp" leva direto para a assistente.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {e.publicado ? (
            <a href={e.url} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-2 break-all text-sm font-medium text-primary underline">
              {e.url} <ExternalLink className="size-4 shrink-0" />
            </a>
          ) : (
            <span className="text-sm text-muted">Endereço depois de publicar: {e.url}</span>
          )}
          {podeEditar && (
            <span className="ml-auto flex gap-2">
              {e.publicado
                ? <Botao variante="secundario" disabled={publicar.isPending} onClick={() => publicar.mutate(false)}>Tirar do ar</Botao>
                : <Botao disabled={!e.pode_publicar || mudou || publicar.isPending} onClick={() => publicar.mutate(true)}
                    title={mudou ? 'Salve o layout antes de publicar' : undefined}>Publicar site</Botao>}
            </span>
          )}
        </div>
        {!e.pode_publicar && <p className="mt-2 text-xs text-muted">Para publicar, conclua antes os Primeiros passos.</p>}
      </Secao>

      <SecaoEnderecoSite
        base={base}
        estado={e}
        podeEditar={podeEditar}
        onAtualizado={(novo) => qc.setQueryData(chave, novo)}
      />

      <Secao
        titulo="Widget de agendamento no site"
        icone={<MessageSquare className="size-5" />}
        acao={e.widget_agendamento ? <Selo cor="verde">ativo</Selo> : <Selo cor="cinza">desativado</Selo>}
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <p className="max-w-3xl text-sm text-muted">
            Quando ativado, o site mostra o botão flutuante <strong>"Agendar pelo site"</strong> (além dos botões do WhatsApp).
            Ao abrir o módulo de conversa, o visitante precisa informar obrigatoriamente <strong>nome completo e WhatsApp</strong>
            para falar com a assistente e marcar o horário direto pela página.
          </p>
          <label className="inline-flex cursor-pointer items-center gap-2.5 rounded-xl border border-line bg-surface-muted/60 px-3.5 py-2 text-sm font-medium">
            <input
              type="checkbox"
              disabled={!podeEditar || alternarWidget.isPending}
              checked={Boolean(e.widget_agendamento)}
              onChange={(ev) => alternarWidget.mutate(ev.target.checked)}
              className="size-4 accent-[var(--primary)]"
            />
            {e.widget_agendamento ? 'Mostrar widget no site' : 'Ativar widget no site'}
          </label>
        </div>
      </Secao>

      <Secao titulo="Layout">
        <fieldset disabled={!podeEditar}>
          <legend className="sr-only">Escolha o layout do site</legend>
          <div className="grid gap-3 md:grid-cols-3">
            {e.layouts.map((l) => (
              <label key={l.id}
                className={`flex cursor-pointer flex-col gap-1 rounded-2xl border p-4 transition has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary ${layout === l.id ? 'border-primary bg-primary-soft' : 'border-line hover:border-muted'}`}>
                <span className="flex items-center gap-2 font-medium">
                  <input type="radio" name="layout" value={l.id} checked={layout === l.id} onChange={() => setLayout(l.id)}
                    className="size-4 accent-[var(--primary)]" />
                  {l.nome}
                  {l.id === e.template && <span className="text-xs font-normal text-muted">(atual)</span>}
                </span>
                <span className="text-sm text-muted">{l.descricao}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {podeEditar && mudou && (
          <div className="mt-4 flex justify-end gap-2">
            <Botao variante="fantasma" onClick={() => setLayout(e.template)}>Voltar ao atual</Botao>
            <Botao disabled={salvar.isPending} onClick={() => salvar.mutate()}>{salvar.isPending ? 'Salvando…' : 'Salvar layout'}</Botao>
          </div>
        )}
      </Secao>

      <Secao titulo={`Cor do layout ${nomeLayout}`}>
        <p className="mb-4 max-w-3xl text-sm text-muted">
          Cada layout pode ter a sua cor. Ela vale só para o site; o painel continua com a cor da clínica.
        </p>
        <fieldset disabled={!podeEditar} className="flex flex-wrap items-center gap-3">
          <legend className="sr-only">Cor do layout</legend>
          <BolinhaCor cor={e.cor_clinica} rotulo="Cor da clínica" ativa={!corAtual} onClick={() => setCores({ ...cores, [layout]: null })} destaque />
          {CORES_SUGERIDAS.filter((c) => c.cor !== e.cor_clinica).map((c) => (
            <BolinhaCor key={c.cor} cor={c.cor} rotulo={c.nome} ativa={corAtual === c.cor} onClick={() => setCores({ ...cores, [layout]: c.cor })} />
          ))}
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="color" value={corAtual ?? e.cor_clinica} onChange={(ev) => setCores({ ...cores, [layout]: ev.target.value })}
              className="size-9 cursor-pointer rounded-full border border-line bg-transparent p-0.5" aria-label="Escolher outra cor" />
            Outra cor
          </label>
          <span className="font-mono text-xs text-muted">{corAtual ?? `${e.cor_clinica} (da clínica)`}</span>
        </fieldset>
        {corAtual && corValida(corAtual) && !corOk && (
          <p role="alert" className="mt-3 text-sm text-red-700 dark:text-red-400">Essa cor é clara demais: o texto branco dos botões ficaria difícil de ler. Escolha um tom mais escuro.</p>
        )}
        {podeEditar && corMudou && (
          <div className="mt-4 flex justify-end gap-2">
            <Botao variante="fantasma" onClick={() => setCores({ ...cores, [layout]: e.cores[layout] ?? null })}>Desfazer</Botao>
            <Botao disabled={!corOk || salvarCor.isPending} onClick={() => salvarCor.mutate()}>{salvarCor.isPending ? 'Salvando…' : 'Salvar cor'}</Botao>
          </div>
        )}
      </Secao>

      <FotosEquipe podeEditar={podeEditar} />

      <SiteConteudo podeEditar={podeEditar} onSalvo={() => setVersaoPrevia((v) => v + 1)} />

      <Secao titulo="Prévia" acao={
        <div role="group" aria-label="Tamanho da prévia" className="flex gap-1 rounded-xl bg-surface-muted p-1">
          <BotaoTamanho ativo={!celular} onClick={() => setCelular(false)} icone={<Monitor className="size-4" />} rotulo="Computador" />
          <BotaoTamanho ativo={celular} onClick={() => setCelular(true)} icone={<Smartphone className="size-4" />} rotulo="Celular" />
        </div>
      }>
        <div className="flex justify-center rounded-2xl bg-surface-muted p-3">
          <iframe key={`${previa}#${versaoPrevia}`} title={`Prévia do site no layout ${nomeLayout}`} src={previa}
            className={`h-[720px] rounded-xl border border-line bg-white transition-[width] ${celular ? 'w-[390px]' : 'w-full'}`} />
        </div>
      </Secao>
    </div>
  )
}

function BotaoTamanho({ ativo, onClick, icone, rotulo }: { ativo: boolean; onClick: () => void; icone: ReactNode; rotulo: string }) {
  return (
    <button type="button" aria-pressed={ativo} onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm ${ativo ? 'bg-surface font-medium shadow-sm' : 'text-muted'}`}>
      {icone}{rotulo}
    </button>
  )
}

/** Issue #12: escolha entre manter o endereço padrão da plataforma ou apontar um domínio próprio apenas para o site. */
function SecaoEnderecoSite({
  base,
  estado,
  podeEditar,
  onAtualizado,
}: {
  base: string
  estado: EstadoSite
  podeEditar: boolean
  onAtualizado: (novo: EstadoSite) => void
}) {
  const aviso = useAviso()
  const [modo, setModo] = useState<'padrao' | 'proprio'>(estado.dominio_proprio ? 'proprio' : 'padrao')
  const [dominio, setDominio] = useState(estado.dominio_proprio ?? '')
  const [statusDns, setStatusDns] = useState<VerificacaoDns | null>(null)

  useEffect(() => {
    setModo(estado.dominio_proprio ? 'proprio' : 'padrao')
    setDominio(estado.dominio_proprio ?? '')
  }, [estado.dominio_proprio])

  const salvarDominio = useMutation({
    mutationFn: (valor: string | null) => api.put<EstadoSite>(`${base}/dominio`, { dominio: valor }),
    onSuccess: (novo) => {
      onAtualizado(novo)
      setStatusDns(null)
      aviso.ok(
        novo.dominio_proprio
          ? `Domínio ${novo.dominio_proprio} salvo! Confira abaixo o apontamento DNS.`
          : 'Site configurado para usar apenas o endereço padrão da plataforma.',
      )
    },
    onError: aviso.erro,
  })

  const verificar = useMutation({
    mutationFn: () => api.get<VerificacaoDns>(`${base}/dominio/verificar`),
    onSuccess: (res) => setStatusDns(res),
    onError: aviso.erro,
  })

  const urlPadrao = estado.url_padrao || estado.url
  const dns = statusDns?.instrucoes ?? estado.dns
  const domLimpo = dominio.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/+$/, '')
  const ehDdns = Boolean(dns?.eh_ddns) || /\.(duckdns\.org|ddns\.net|hopto\.org|zapto\.org|myftp\.org)$/.test(domLimpo)
  const digitouRaiz = Boolean(domLimpo) && !ehDdns && !domLimpo.startsWith('www.') && domLimpo.split('.').length <= (domLimpo.endsWith('.br') ? 3 : 2)
  const ipAlvo = dns?.ip_servidor ?? 'IP público da VPS'

  return (
    <Secao
      titulo="Endereço do site (padrão ou domínio próprio)"
      icone={<Link2 className="size-5" />}
      acao={estado.dominio_proprio ? <Selo cor="verde">domínio próprio</Selo> : <Selo>endereço padrão</Selo>}
    >
      <p className="mb-4 max-w-3xl text-sm text-muted">
        Você pode manter o endereço gratuito da plataforma ou conectar um domínio próprio da clínica (ex.:{' '}
        <span className="font-mono text-xs">www.suaclinica.com.br</span>). O domínio próprio abre{' '}
        <strong>exclusivamente o site da clínica</strong> — o painel administrativo nunca fica exposto nele.
      </p>

      <fieldset disabled={!podeEditar} className="grid gap-3 md:grid-cols-2">
        <legend className="sr-only">Modo de endereço do site</legend>
        <label
          className={`flex cursor-pointer flex-col gap-1.5 rounded-2xl border p-4 transition ${
            modo === 'padrao' ? 'border-primary bg-primary-soft' : 'border-line hover:border-muted'
          }`}
        >
          <span className="flex items-center gap-2 font-medium">
            <input
              type="radio"
              name="modo-endereco-site"
              checked={modo === 'padrao'}
              onChange={() => setModo('padrao')}
              className="size-4 accent-[var(--primary)]"
            />
            Endereço padrão da plataforma
          </span>
          <span className="text-xs text-muted">
            Funciona imediatamente, sem precisar comprar domínio nem configurar DNS.
          </span>
          <span className="mt-1 break-all font-mono text-xs text-text">{urlPadrao}</span>
        </label>

        <label
          className={`flex cursor-pointer flex-col gap-1.5 rounded-2xl border p-4 transition ${
            modo === 'proprio' ? 'border-primary bg-primary-soft' : 'border-line hover:border-muted'
          }`}
        >
          <span className="flex items-center gap-2 font-medium">
            <input
              type="radio"
              name="modo-endereco-site"
              checked={modo === 'proprio'}
              onChange={() => setModo('proprio')}
              className="size-4 accent-[var(--primary)]"
            />
            Domínio personalizado (DNS próprio)
          </span>
          <span className="text-xs text-muted">
            Use o domínio da sua clínica apontando o DNS apenas para o site. O link padrão continua funcionando como atalho.
          </span>
          {estado.dominio_proprio && (
            <span className="mt-1 break-all font-mono text-xs text-primary">https://{estado.dominio_proprio}</span>
          )}
        </label>
      </fieldset>

      {modo === 'padrao' && estado.dominio_proprio && podeEditar && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface-muted/60 p-4">
          <p className="text-sm">
            Atualmente o domínio <strong>{estado.dominio_proprio}</strong> está vinculado. Deseja desativar o domínio personalizado e manter apenas o endereço padrão?
          </p>
          <Botao
            variante="secundario"
            disabled={salvarDominio.isPending}
            onClick={() => salvarDominio.mutate(null)}
          >
            {salvarDominio.isPending ? 'Salvando…' : 'Usar apenas endereço padrão'}
          </Botao>
        </div>
      )}

      {modo === 'proprio' && (
        <div className="mt-4 flex flex-col gap-4 rounded-2xl border border-line bg-surface-muted/40 p-4">
          <form
            onSubmit={(ev) => {
              ev.preventDefault()
              if (domLimpo) salvarDominio.mutate(domLimpo)
            }}
            className="flex flex-wrap items-end gap-3"
          >
            <div className="min-w-[16rem] flex-1">
              <label htmlFor="campo-dominio-site" className="mb-1 block text-xs font-medium text-muted">
                Domínio da clínica (sem https://)
              </label>
              <Entrada
                id="campo-dominio-site"
                className="w-full"
                disabled={!podeEditar || salvarDominio.isPending}
                value={dominio}
                onChange={(ev) => setDominio(ev.target.value)}
                placeholder="Ex.: www.suaclinica.com.br ou suaclinica.com.br"
              />
            </div>
            {podeEditar && (
              <div className="flex flex-wrap gap-2">
                <Botao type="submit" disabled={!domLimpo || salvarDominio.isPending}>
                  {salvarDominio.isPending ? 'Salvando…' : 'Salvar domínio'}
                </Botao>
                {estado.dominio_proprio && (
                  <Botao
                    type="button"
                    variante="secundario"
                    disabled={verificar.isPending}
                    onClick={() => verificar.mutate()}
                  >
                    <RefreshCw className={`size-4 ${verificar.isPending ? 'animate-spin' : ''}`} />
                    {verificar.isPending ? 'Verificando…' : 'Verificar DNS'}
                  </Botao>
                )}
              </div>
            )}
          </form>

          {statusDns && (
            <div
              role="status"
              className={`flex items-start gap-2.5 rounded-xl border p-3 text-sm ${
                statusDns.apontado
                  ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
                  : 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200'
              }`}
            >
              {statusDns.apontado ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
              ) : (
                <Clock className="mt-0.5 size-4 shrink-0" />
              )}
              <span>{statusDns.mensagem}</span>
            </div>
          )}

          {dns && (
            <div className="rounded-xl border border-line bg-surface p-3.5 text-xs">
              <p className="mb-2 font-semibold text-text">
                {ehDdns
                  ? 'Como configurar no painel de DNS dinâmico (ex.: DuckDNS):'
                  : 'Como configurar no seu provedor de domínio (Registro.br, Hostinger, GoDaddy, Cloudflare):'}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-line text-muted">
                    <tr>
                      <th className="py-1.5 pr-4 font-medium">Caso</th>
                      <th className="py-1.5 pr-4 font-medium">Tipo</th>
                      <th className="py-1.5 pr-4 font-medium">Nome / Host</th>
                      <th className="py-1.5 font-medium">Apontar para (Valor)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line font-mono">
                    {ehDdns ? (
                      <tr className="font-semibold text-text">
                        <td className="py-2 pr-4 font-sans">Endereço dinâmico (IPv4 direto)</td>
                        <td className="py-2 pr-4">A (current ip)</td>
                        <td className="py-2 pr-4">{domLimpo || dns.nome_registro}</td>
                        <td className="py-2 break-all">{ipAlvo}</td>
                      </tr>
                    ) : dns.alvo_cname ? (
                      <>
                        <tr className={!digitouRaiz ? 'font-semibold text-text' : 'text-muted'}>
                          <td className="py-2 pr-4 font-sans">Subdomínio (recomendado)</td>
                          <td className="py-2 pr-4">CNAME</td>
                          <td className="py-2 pr-4">{estado.dominio_proprio && dns.eh_subdominio ? dns.nome_registro : 'www'}</td>
                          <td className="py-2 break-all">{dns.alvo_cname}</td>
                        </tr>
                        <tr className={digitouRaiz ? 'font-semibold text-text' : 'text-muted'}>
                          <td className="py-2 pr-4 font-sans">Domínio raiz (sem www)</td>
                          <td className="py-2 pr-4">{dns.ip_servidor ? 'A' : 'CNAME / ALIAS'}</td>
                          <td className="py-2 pr-4">@</td>
                          <td className="py-2 break-all">{dns.ip_servidor ?? dns.alvo_cname}</td>
                        </tr>
                      </>
                    ) : (
                      <>
                        <tr className={!digitouRaiz ? 'font-semibold text-text' : 'text-muted'}>
                          <td className="py-2 pr-4 font-sans">Subdomínio (com www)</td>
                          <td className="py-2 pr-4">A</td>
                          <td className="py-2 pr-4">{estado.dominio_proprio && dns.eh_subdominio ? dns.nome_registro : 'www'}</td>
                          <td className="py-2 break-all">{ipAlvo}</td>
                        </tr>
                        <tr className={digitouRaiz ? 'font-semibold text-text' : 'text-muted'}>
                          <td className="py-2 pr-4 font-sans">Domínio raiz (sem www)</td>
                          <td className="py-2 pr-4">A</td>
                          <td className="py-2 pr-4">@</td>
                          <td className="py-2 break-all">{ipAlvo}</td>
                        </tr>
                      </>
                    )}
                  </tbody>
                </table>
              </div>
              {!ehDdns && (
                <p className="mt-2 text-muted">
                  Dica: se cadastrar as duas entradas (<span className="font-mono">@</span> e <span className="font-mono">www</span>), o sistema redireciona automaticamente para o endereço principal salvo aqui.
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </Secao>
  )
}

function BolinhaCor({ cor, rotulo, ativa, onClick, destaque }: { cor: string; rotulo: string; ativa: boolean; onClick: () => void; destaque?: boolean }) {
  return (
    <button type="button" title={rotulo} aria-label={rotulo} aria-pressed={ativa} onClick={onClick}
      className={`grid size-9 place-items-center rounded-full ring-offset-2 ring-offset-surface transition ${ativa ? 'ring-2 ring-text' : ''}`}
      style={{ background: cor }}>
      {destaque && <span className="text-[10px] font-bold text-white">●</span>}
    </button>
  )
}

/** Fotos de quem aparece no site. Com mais de uma pessoa, o site mostra um carrossel que troca sozinho. */
function FotosEquipe({ podeEditar }: { podeEditar: boolean }) {
  const { clinica } = useClinica()
  const base = `/clinics/${clinica.id}/config`
  const q = useQuery({ queryKey: ['config', 'profissionais', clinica.id], queryFn: () => api.get<{ profissionais: ProfissionalCfg[] }>(`${base}/profissionais`) })
  const ativos = (q.data?.profissionais ?? []).filter((p) => p.ativo)
  if (!q.data) return null
  return (
    <Secao titulo="Fotos da equipe">
      <p className="mb-4 max-w-3xl text-sm text-muted">
        {ativos.length > 1
          ? 'Com mais de um profissional, o topo do site vira um carrossel que mostra cada pessoa. Quem tem foto aparece primeiro.'
          : 'A foto aparece em destaque no topo do site.'} A apresentação curta de cada um fica em Configurações › Profissionais.
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        {ativos.map((p) => (
          <div key={p.id}>
            <p className="mb-1 text-sm font-medium">{p.nome}</p>
            {podeEditar
              ? <FotoProfissional id={p.id} base={base} nome={p.nome} versao={p.foto_versao} />
              : <p className="text-sm text-muted">{p.foto_versao ? 'Com foto' : 'Sem foto'}</p>}
          </div>
        ))}
      </div>
    </Secao>
  )
}
