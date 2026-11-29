import { useCallback, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Plus } from 'lucide-react'
import type { Consulta } from '../lib/api'
import { PageHeader } from '../components/PageHeader'
import { AgendaSemana } from '../components/agenda/AgendaSemana'
import { AgendaDia } from '../components/agenda/AgendaDia'
import { useCelular } from '../lib/celular'
import { ModalConsulta } from '../components/agenda/ModalConsulta'
import { ModalNovaConsulta, type Previa } from '../components/agenda/ModalNovaConsulta'
import { Botao } from '../components/ui'
import { useTermos } from '../lib/termos'

export function Agenda() {
  const pal = useTermos()
  const [aberta, setAberta] = useState<Consulta | null>(null)
  const [previa, setPrevia] = useState<Previa | undefined>()
  // ?dia=2026-11-24&consulta=<id> (sino: abre a consulta) ou ?dia=2026-11-24&destaque=<id> (CRM: vai para a data e destaca)
  const [busca, setBusca] = useSearchParams()
  const diaPedido = busca.get('dia')
  const consultaPedida = busca.get('consulta')
  const destaquePedido = busca.get('destaque')
  const ir = useMemo(() => {
    if (!diaPedido || !/^\d{4}-\d{2}-\d{2}$/.test(diaPedido)) return undefined
    return { dia: diaPedido, consultaId: consultaPedida, destaqueId: destaquePedido }
  }, [diaPedido, consultaPedida, destaquePedido])
  const irFeito = useCallback(() => setBusca({}, { replace: true }), [setBusca])
  const celular = useCelular()

  if (celular) {
    // Etapa 33: no celular, só a lista do dia
    return (
      <>
        <div className="mb-3 flex items-center justify-between gap-3">
          <h1 className="text-2xl font-bold tracking-tight">Agenda</h1>
          <Botao onClick={() => setPrevia({})}><Plus className="size-4" />Marcar</Botao>
        </div>
        <AgendaDia ir={ir} onIrFeito={irFeito} onConsulta={setAberta} />
        <ModalConsulta consulta={aberta} onFechar={() => setAberta(null)} />
        <ModalNovaConsulta aberto={!!previa} previa={previa} onFechar={() => setPrevia(undefined)} />
      </>
    )
  }

  return (
    <>
      <div className="flex items-start justify-between gap-4">
        <PageHeader titulo="Agenda" subtitulo={`Clique num horário vazio para marcar; clique em ${pal.uma} ${pal.atendimento} para ver ou alterar`} />
        <Botao onClick={() => setPrevia({})}><Plus className="size-4" />{pal.Nova} {pal.atendimento}</Botao>
      </div>
      <div className="h-[calc(100vh-220px)] min-h-[520px] rounded-3xl bg-surface p-5">
        <AgendaSemana ir={ir} onIrFeito={irFeito} onConsulta={setAberta} onVazio={(dia, hora, professionalId) => setPrevia({ dia, hora, professionalId })} />
      </div>
      <ModalConsulta consulta={aberta} onFechar={() => setAberta(null)} />
      <ModalNovaConsulta aberto={!!previa} previa={previa} onFechar={() => setPrevia(undefined)} />
    </>
  )
}
