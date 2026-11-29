import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing, CalendarClock, CheckCircle2, Clock, Inbox, Send } from 'lucide-react'
import { api, type HistoricoRetorno, type Paciente } from '../lib/api'
import { useClinica } from '../lib/clinica'
import { dataHora, hora, telefone } from '../lib/formato'
import { useTermos } from '../lib/termos'
import { useAviso } from './Aviso'
import { SeloStatus } from './agenda/status'
import { Botao, Modal, Selo, Vazio } from './ui'

function dataCompleta(iso: string, tz: string): string {
  return new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: tz }).format(new Date(iso))
}

function ymdBr(ymd: string): string {
  return ymd.split('-').reverse().join('/')
}

function pluralDias(n: number): string {
  const abs = Math.abs(n)
  return abs === 1 ? '1 dia' : `${abs} dias`
}

const STATUS_MSG: Record<string, string> = {
  agendada: 'na fila',
  enviada: 'enviada',
  entregue: 'entregue',
  lida: 'lida',
  falhou: 'falhou',
  cancelada: 'cancelada',
}

/** Issue #3: todas as datas do cliente + cálculo de retorno (6 meses) + disparo de mensagem quando vencer. */
export function ModalRetorno({ paciente, onFechar }: { paciente: Paciente | null; onFechar: () => void }) {
  const { clinica } = useClinica()
  const pal = useTermos()
  const aviso = useAviso()
  const qc = useQueryClient()
  const tz = clinica.timezone
  const [texto, setTexto] = useState('')

  const q = useQuery({
    queryKey: ['historico-retorno', clinica.id, paciente?.id],
    queryFn: () => api.get<HistoricoRetorno>(`/clinics/${clinica.id}/patients/${paciente!.id}/historico-retorno`),
    enabled: !!paciente,
  })
  const d = q.data

  useEffect(() => {
    setTexto(d?.mensagem_sugerida ?? '')
  }, [d?.mensagem_sugerida, paciente?.id])

  const disparar = useMutation({
    mutationFn: () => api.post(`/clinics/${clinica.id}/patients/${paciente!.id}/retorno`, { texto: texto.trim() || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['historico-retorno', clinica.id, paciente?.id] })
      qc.invalidateQueries({ queryKey: ['mensagens'] })
      qc.invalidateQueries({ queryKey: ['pacientes'] })
      aviso.ok('Mensagem de retorno colocada na fila para envio pelo WhatsApp.')
    },
    onError: aviso.erro,
  })

  if (!paciente) return null
  const nome = paciente.name ?? telefone(paciente.phone)

  return (
    <Modal titulo={`Histórico e retorno · ${nome}`} aberto onFechar={onFechar} largura="max-w-2xl">
      {q.isLoading || !d ? (
        <p className="py-8 text-center text-sm text-muted">Carregando datas…</p>
      ) : (
        <div className="space-y-5">
          {/* Conta dos 6 meses + disparo */}
          <section className="rounded-2xl border border-line bg-surface-muted/60 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <CalendarClock className="size-4 text-primary" />
                  Retorno de {d.retorno_meses} {d.retorno_meses === 1 ? 'mês' : 'meses'}
                </div>
                {d.ultima_consulta && d.data_retorno ? (
                  <p className="text-sm text-muted">
                    Últim{pal.o} {pal.atendimento} realizad{pal.o}: <b className="text-text">{dataCompleta(d.ultima_consulta, tz)}</b>
                    {d.dias_desde_ultima !== null && <> (há {pluralDias(d.dias_desde_ultima)})</>}
                    {' · '}Retorno em <b className="text-text">{ymdBr(d.data_retorno)}</b>.
                  </p>
                ) : (
                  <p className="text-sm text-muted">
                    Este {pal.cliente} ainda não tem {pal.atendimento} realizad{pal.o} para calcular o retorno de {d.retorno_meses} meses.
                  </p>
                )}
              </div>

              {d.proxima_consulta ? (
                <Selo cor="verde"><CheckCircle2 className="size-3" />Já tem {pal.atendimento} em {dataCompleta(d.proxima_consulta, tz)}</Selo>
              ) : d.passou_retorno ? (
                <Selo cor="ambar">
                  <BellRing className="size-3" />
                  {d.dias_para_retorno === 0
                    ? `Completou ${d.retorno_meses} meses hoje`
                    : `Passou de ${d.retorno_meses} meses (há ${pluralDias(d.dias_para_retorno ?? 0)})`}
                </Selo>
              ) : d.data_retorno && d.dias_para_retorno !== null ? (
                <Selo cor="azul"><Clock className="size-3" />Faltam {pluralDias(d.dias_para_retorno)}</Selo>
              ) : null}
            </div>

            {d.ultimo_retorno && (
              <p className="mt-2 text-xs text-muted">
                Último convite de retorno: <b>{STATUS_MSG[d.ultimo_retorno.status] ?? d.ultimo_retorno.status}</b> em {dataHora(d.ultimo_retorno.quando, tz)}.
              </p>
            )}

            <div className="mt-4 space-y-2 border-t border-line pt-3">
              {d.pode_disparar && (
                <label className="block text-xs font-medium text-muted">
                  Mensagem que será enviada chamando para voltar
                  <textarea
                    rows={3}
                    maxLength={1000}
                    value={texto}
                    onChange={(e) => setTexto(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm font-normal text-text outline-none focus:border-primary"
                  />
                </label>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted">
                  {d.pode_disparar
                    ? 'Já passou do prazo: você pode disparar a notificação chamando para voltar.'
                    : d.optout_disparos
                      ? `Este ${pal.cliente} pediu para não receber disparos (PARAR).`
                      : d.proxima_consulta
                        ? `Já existe ${pal.uma} ${pal.atendimento} marcad${pal.o} para este ${pal.cliente}.`
                        : d.data_retorno && d.dias_para_retorno !== null
                          ? `O disparo fica liberado em ${ymdBr(d.data_retorno)} (faltam ${pluralDias(d.dias_para_retorno)}).`
                          : `O disparo fica liberado ${d.retorno_meses} meses após ${pal.o === 'a' ? 'a' : 'o'} últim${pal.o} ${pal.atendimento} realizad${pal.o}.`}
                </p>
                <Botao
                  disabled={!d.pode_disparar || !texto.trim() || disparar.isPending}
                  onClick={() => disparar.mutate()}
                  title={d.pode_disparar ? 'Enviar mensagem chamando para voltar' : `Disponível após completar ${d.retorno_meses} meses`}
                >
                  <Send className="size-4" />
                  {disparar.isPending ? 'Enviando…' : 'Chamar para voltar'}
                </Botao>
              </div>
            </div>
          </section>

          {/* Todas as datas do cliente */}
          <div>
            <h3 className="mb-2 text-sm font-semibold">Todas as datas ({d.consultas.length})</h3>
            {d.consultas.length === 0 ? (
              <Vazio icone={<Inbox className="size-7" />} texto={`Nenhuma data registrada para este ${pal.cliente}.`} />
            ) : (
              <ul className="max-h-72 divide-y divide-line overflow-y-auto rounded-2xl border border-line">
                {d.consultas.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-sm">
                    <div className="min-w-0">
                      <div className="font-medium">
                        {dataCompleta(c.starts_at, tz)} · {hora(c.starts_at, tz)}
                      </div>
                      <div className="truncate text-xs text-muted">
                        {c.procedimento} · {c.profissional}
                      </div>
                    </div>
                    <SeloStatus status={c.status} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Modal>
  )
}
