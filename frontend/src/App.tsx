import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Outlet, Route, Routes } from 'react-router-dom'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { opcoesPersistencia, queryClient } from './lib/cache'
import { ProvedorAvisos } from './components/Aviso'
import { Sidebar } from './components/Sidebar'
import { Topbar } from './components/Topbar'
import { ProvedorAuth, useAuth } from './lib/auth'
import { ProvedorClinica, useClinica } from './lib/clinica'
import { Agenda } from './pages/Agenda'
import { Clientes } from './pages/Clientes'
import { Crm } from './pages/Crm'
import { Dashboard } from './pages/Dashboard'
import { AvisoIaDesligada } from './pages/config/IaClinica'
import { AvisoTetoIa } from './pages/config/UsoIa'
import { AguardandoConfiguracao, AvisoPendencias, PrimeirosPassos } from './pages/PrimeirosPassos'
import { BarraCelular, SoComputador, TopoCelular } from './components/MenuCelular'
import { useCelular } from './lib/celular'

// Telas secundárias carregadas sob demanda para enxugar o bundle inicial
const AdminLayout = lazy(() => import('./pages/admin/AdminLayout').then((m) => ({ default: m.AdminLayout })))
const AdminClinicas = lazy(() => import('./pages/admin/Clinicas').then((m) => ({ default: m.AdminClinicas })))
const AdminClinicaDetalhe = lazy(() => import('./pages/admin/ClinicaDetalhe').then((m) => ({ default: m.AdminClinicaDetalhe })))
const AdminUso = lazy(() => import('./pages/admin/Uso').then((m) => ({ default: m.AdminUso })))
const AdminPlataforma = lazy(() => import('./pages/admin/Plataforma').then((m) => ({ default: m.AdminPlataforma })))
const Configuracoes = lazy(() => import('./pages/Configuracoes').then((m) => ({ default: m.Configuracoes })))
const Conversas = lazy(() => import('./pages/Conversas').then((m) => ({ default: m.Conversas })))
const Relatorios = lazy(() => import('./pages/Relatorios').then((m) => ({ default: m.Relatorios })))
const Mensagens = lazy(() => import('./pages/Mensagens').then((m) => ({ default: m.Mensagens })))
const Demo = lazy(() => import('./pages/Demo').then((m) => ({ default: m.Demo })))
const RedefinirSenha = lazy(() => import('./pages/RedefinirSenha').then((m) => ({ default: m.RedefinirSenha })))

const CarregandoTela = <div className="grid h-full min-h-40 place-items-center text-sm text-muted">Carregando…</div>


function Layout() {
  const celular = useCelular()
  if (celular) {
    // Etapa 33: no celular, topo enxuto + abas embaixo (sem a barra lateral nem a gestão)
    return (
      <div className="flex h-full flex-col">
        <main className="flex-1 overflow-y-auto pb-20">
          <TopoCelular />
          <div className="px-4 pt-4">
            <AvisoIaDesligada />
            <AvisoTetoIa />
            <Outlet />
          </div>
        </main>
        <BarraCelular />
      </div>
    )
  }
  return (
    <div className="flex h-full">
      <Sidebar />
      <main className="min-w-0 flex-1 overflow-y-auto">
        <Topbar />
        <div className="px-10 pb-10 pt-2">
          <AvisoIaDesligada />
          <AvisoTetoIa />
          <AvisoPendencias />
          <Outlet />
        </div>
      </main>
    </div>
  )
}

/** Tudo que exige login: painel da clínica e demonstração. */
function AreaLogada() {
  return (
    <ProvedorAuth>
      <Outlet />
    </ProvedorAuth>
  )
}

/** Painel de UMA clínica (a do usuário; o super admin escolhe pelo "Entrar como"). */
function AreaClinica() {
  return (
    <ProvedorClinica>
      <Portao />
    </ProvedorClinica>
  )
}

/** 10C (D52): clínica sem a configuração inicial concluída → o admin vê só os "Primeiros passos"; os outros esperam. */
function Portao() {
  const { clinica } = useClinica()
  const { usuario } = useAuth()
  const celular = useCelular()
  if (clinica.configurada) return <Outlet />
  const papel = usuario.super_admin ? 'super_admin' : usuario.clinicas.find((c) => c.clinic_id === clinica.id)?.papel
  return papel === 'clinic_admin' || papel === 'super_admin'
    ? <SoComputador celular={celular}><PrimeirosPassos /></SoComputador>
    : <AguardandoConfiguracao />
}

/** Etapa 33: gestão (Relatórios, Configurações, Admin geral) só no computador. */
function SoGestao({ children }: { children: ReactNode }) {
  const celular = useCelular()
  return <SoComputador celular={celular}>{children}</SoComputador>
}

export default function App() {
  return (
    <PersistQueryClientProvider client={queryClient} persistOptions={opcoesPersistencia}>
      <ProvedorAvisos>
        <BrowserRouter>
          <Suspense fallback={CarregandoTela}>
            <Routes>
              <Route path="redefinir-senha" element={<RedefinirSenha />} />
              <Route element={<AreaLogada />}>
                <Route path="admin" element={<SoGestao><AdminLayout /></SoGestao>}>
                  <Route index element={<AdminClinicas />} />
                  <Route path="clinicas/:id" element={<AdminClinicaDetalhe />} />
                  <Route path="uso" element={<AdminUso />} />
                  <Route path="plataforma" element={<AdminPlataforma />} />
                </Route>
                <Route element={<AreaClinica />}>
                  <Route path="demo" element={<Demo />} />
                  <Route element={<Layout />}>
                    <Route index element={<Dashboard />} />
                    <Route path="conversas" element={<Conversas />} />
                    <Route path="crm" element={<Crm />} />
                    <Route path="agenda" element={<Agenda />} />
                    <Route path="mensagens" element={<Mensagens />} />
                    <Route path="clientes" element={<Clientes />} />
                    <Route path="relatorios" element={<SoGestao><Relatorios /></SoGestao>} />
                    <Route path="configuracoes" element={<SoGestao><Configuracoes /></SoGestao>} />
                  </Route>
                </Route>
              </Route>
            </Routes>
          </Suspense>
        </BrowserRouter>
      </ProvedorAvisos>
    </PersistQueryClientProvider>
  )
}
