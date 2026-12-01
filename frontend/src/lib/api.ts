// Cliente da API do backend. Erros de regra chegam como {codigo, mensagem}.

export class ErroApi extends Error {
  codigo: string
  constructor(codigo: string, mensagem: string) {
    super(mensagem)
    this.codigo = codigo
  }
}

export const EVENTO_SESSAO = 'isis:sessao'

async function req<T>(metodo: string, url: string, corpo?: unknown): Promise<T> {
  // Arquivo (logo, foto): vai cru no corpo, com o tipo do próprio arquivo
  const arquivo = corpo instanceof Blob
  const r = await fetch(`/api${url}`, {
    method: metodo,
    headers: corpo ? { 'Content-Type': arquivo ? corpo.type || 'application/octet-stream' : 'application/json' } : undefined,
    body: corpo ? (arquivo ? corpo : JSON.stringify(corpo)) : undefined,
  })
  const dados = await r.json().catch(() => null)
  if (!r.ok) {
    // Sessão vencida ou senha provisória: avisa o ProvedorAuth para mostrar a tela certa
    if (dados?.codigo === 'NAO_AUTENTICADO' || dados?.codigo === 'TROCAR_SENHA') {
      if (!url.startsWith('/auth/')) window.dispatchEvent(new Event(EVENTO_SESSAO))
    }
    if (dados?.codigo) throw new ErroApi(dados.codigo, dados.mensagem)
    const detalhe = Array.isArray(dados?.detail) ? dados.detail.map((d: { msg: string }) => d.msg).join('; ') : dados?.detail
    throw new ErroApi('ERRO', detalhe || `Erro ${r.status}`)
  }
  return dados as T
}

export const api = {
  get: <T>(url: string) => req<T>('GET', url),
  post: <T>(url: string, corpo?: unknown) => req<T>('POST', url, corpo ?? {}),
  patch: <T>(url: string, corpo: unknown) => req<T>('PATCH', url, corpo),
  put: <T>(url: string, corpo: unknown) => req<T>('PUT', url, corpo),
  delete: <T>(url: string) => req<T>('DELETE', url),
}

// ---------------------------------------------------------------- tipos
export type Clinica = {
  id: string
  name: string
  phone: string
  slug: string
  timezone: string
  address: string | null
  horario: { weekday: number; start_time: string; end_time: string }[]
  pausas: { weekday: number; start_time: string; end_time: string }[]
  segmento: string
  termos: Termos
  cor: string
  logo_versao: number | null
  /** D121: o admin geral libera o "Perguntar à assistente" por clínica */
  pergunte_liberado: boolean
  /** Etapa 10A (D46): false = assistente desligada (clínica sem chave de IA) */
  ia_ativa: boolean
  pausada_whatsapp: boolean
  /** nome que a assistente usa com os clientes (Configurações › Assistente) */
  nome_assistente: string
  /** 10C (D51–D54): false = painel mostra só os "Primeiros passos" */
  configurada: boolean
  /** etapas obrigatórias que faltam (depois de concluída vira só aviso) */
  pendencias: string[]
  /** 10B (D45): gasto do mês x teto; "aviso" aos 80%, "pausada" aos 100% */
  uso_ia: SituacaoUsoIa
  /** D55/D61: clínica de apresentação (onde fica o "Reiniciar demonstração") */
  apresentacao: boolean
}

export type SituacaoUsoIa = { gasto_usd: number; teto_usd: number | null; pct: number | null; nivel: 'ok' | 'aviso' | 'pausada' }
export type UsoIa = {
  situacao: SituacaoUsoIa
  cotacao_brl: number | null
  dias: { dia: string; respostas: number; audio_segundos: number; tokens_entrada: number; tokens_saida: number; custo_usd: number }[]
  meses: { mes: string; respostas: number; tokens: number; custo_usd: number }[]
  sem_preco: { provider: string; model: string }[]
}
export type PrecoModelo = { provider: string; model: string; entrada_usd: number; saida_usd: number; cache_usd: number | null; updated_at: string }
export type Precos = { precos: PrecoModelo[]; cotacao_brl: number | null }

export type EtapaInicial = { codigo: 'clinica' | 'assistente' | 'aparencia' | 'horarios' | 'equipe' | 'ia'; titulo: string; ok: boolean; falta: string | null }
export type ConfigInicial = { concluida: boolean; pode_concluir: boolean; etapas: EtapaInicial[] }

/** Etapa 9B: cor principal e logo da clínica */
export type Aparencia = { cor: string; cor_padrao: string; logo_versao: number | null }

/** Palavras do negócio da clínica (Etapa 9): "dentista/paciente/consulta", "profissional/cliente/atendimento"… */
export type Termos = {
  profissional: string
  profissionais: string
  cliente: string
  clientes: string
  atendimento: string
  atendimentos: string
  genero: 'f' | 'm'
  o: string
  sua: string
  da_sua: string
  uma: string
  nova: string
}
export type TermosEditaveis = Partial<Pick<Termos, 'profissional' | 'profissionais' | 'cliente' | 'clientes' | 'atendimento' | 'atendimentos' | 'genero'>>
export type Segmento = { codigo: string; nome: string; termos: TermosEditaveis; lembrete_discreto: boolean; procedimentos: string[] }

export type Profissional = { id: string; name: string; specialty: string | null; color: string | null; service_ids: string[] }
export type Procedimento = { id: string; name: string; description: string | null; duration_min: number; bookable_by_ai: boolean }
export type Cadastros = { profissionais: Profissional[]; procedimentos: Procedimento[] }

export type StatusConsulta = 'agendada' | 'confirmada' | 'cancelada' | 'realizada' | 'faltou'
export type Consulta = {
  id: string
  status: StatusConsulta
  source: string
  starts_at: string
  ends_at: string
  cancel_reason: string | null
  patient_id: string
  paciente: string | null
  telefone: string
  professional_id: string
  profissional: string
  cor: string | null
  service_id: string
  procedimento: string
}

export type Slot = { professional_id: string; profissional: string; starts_at: string; ends_at: string; preferido: boolean }

export type Etapa = 'novo_contato' | 'agendado' | 'confirmado' | 'cancelado'
export type CardCrm = {
  id: string
  name: string | null
  phone: string
  crm_stage: Etapa
  stage_changed_at: string
  last_event: string
  last_activity_at: string
  created_at: string
  atendimento_manual: boolean
  ia_bloqueada: boolean
  recorrente: boolean
  tags: TagCliente[]
  consulta_id: string | null
  proxima_consulta: string | null
  procedimento: string | null
  foto_versao: number | null
}

export type Mensagem = {
  id: string
  kind: 'confirmacao' | 'remarcacao' | 'cancelamento' | 'lembrete' | 'aniversario' | 'campanha' | 'tratamento' | 'pos_consulta' | 'retorno'
  channel: string
  body: string
  status: 'agendada' | 'enviada' | 'entregue' | 'lida' | 'falhou' | 'cancelada'
  created_at: string
  scheduled_for: string
  sent_at: string | null
  error: string | null
  paciente: string | null
  telefone: string
  patient_id?: string
  campaign_id?: string | null
  campanha?: string | null
}

/** Etapa 35 (D130): resumo de cada campanha e dos aniversários do período */
export type Disparo = {
  tipo: 'campanha' | 'aniversario'
  campaign_id: string | null
  titulo: string
  inicio: string
  fim: string
  total: number
  enviadas: number
  entregues: number
  falharam: number
  na_fila: number
  canceladas: number
}

/** Issue #10: resumo executivo para o topo da tela de Relatórios. */
export type ResumoRelatorios = {
  realizadas: number
  agendadas_confirmadas: number
  faltas: number
  canceladas: number
  taxa_comparecimento_pct: number | null
  receita_estimada_reais: number
  novos_pacientes: number
  convertidos_no_periodo: number
  tratamentos_ativos: number
  tratamentos_aguardando: number
  recall_pendentes: number
  aniversariantes_mes: number
}

export type Paciente = {
  id: string
  name: string | null
  phone: string
  /** Etapa 29 (D112): arquivado sai das listas; tem_consultas decide se dá para excluir de vez */
  arquivado_em: string | null
  ia_bloqueada: boolean
  tem_consultas: boolean
  birth_date: string | null
  drive_url: string | null
  notas: number
  origin: string
  crm_stage: Etapa
  dentista_referencia: string | null
  ultima_consulta: string | null
  proxima_consulta: string | null
  retorno_em: string | null
  retorno_vencido: boolean
  foto_versao: number | null
  tags: TagCliente[]
  convenio: 'particular' | 'convenio' | 'a_definir' | null
  insurance_id: string | null
}

/** Issue #3: histórico de datas do cliente e cálculo de retorno (6 meses). */
export type HistoricoRetorno = {
  retorno_meses: number
  ultima_consulta: string | null
  proxima_consulta: string | null
  data_retorno: string | null
  dias_desde_ultima: number | null
  dias_para_retorno: number | null
  passou_retorno: boolean
  pode_disparar: boolean
  optout_disparos: boolean
  mensagem_sugerida: string
  ultimo_retorno: { id: string; status: string; quando: string } | null
  consultas: {
    id: string
    starts_at: string
    ends_at: string
    status: StatusConsulta
    cancel_reason: string | null
    procedimento: string
    profissional: string
  }[]
}

/** Etapa 9C: histórico de observações do cliente e pasta do Drive */
export type NotaCliente = {
  id: string
  texto: string
  autor: string
  criado_em: string
  editado_em: string | null
  pode_editar: boolean
  pode_apagar: boolean
}
export type Observacoes = { drive_url: string | null; notas: NotaCliente[] }

export type Dashboard = {
  hoje: string
  consultas_hoje: Consulta[]
  confirmadas: number
  pendentes: number
  precisando_humano: number
  leads_parados: number
  mensagens_na_fila: number
  esperando: { id: string; name: string | null; phone: string; channel: 'web' | 'whatsapp'; last_message_at: string; ultima_mensagem: string | null }[]
  parados: { id: string; name: string | null; phone: string; last_event: string; last_activity_at: string }[]
  fila: { id: string; kind: Mensagem['kind']; body: string; scheduled_for: string; attempts: number; error: string | null; paciente: string | null; phone: string }[]
  aniversariantes: { id: string; name: string; phone: string }[]
}

/** entrega (D85): o que o WhatsApp avisou das respostas enviadas; null = sem informação (site, recebida, antiga) */
export type MensagemChat = {
  id: string
  direction: 'in' | 'out'
  author: string
  content: string
  created_at: string
  canal?: 'web' | 'whatsapp'
  entrega?: 'enviada' | 'entregue' | 'lida' | null
}

/** Issue #5: resumo automático no handoff e item da caixa de entrada de Conversas. */
export type HandoffResumo = { motivo: string | null; resumo: string | null; quando: string | null }
export type ItemConversa = {
  id: string
  patient_id: string
  channel: 'web' | 'whatsapp'
  status: 'ativa' | 'humano' | 'encerrada'
  last_message_at: string
  name: string | null
  phone: string
  ia_bloqueada: boolean
  crm_stage: Etapa
  ultima_mensagem: string | null
  ultima_direcao: 'in' | 'out' | null
  ultimo_autor: string | null
  esperando_equipe: boolean
  consulta_id: string | null
  proxima_consulta: string | null
  procedimento: string | null
  notas: number
  foto_versao: number | null
  tags: TagCliente[]
  handoff: HandoffResumo | null
}

export type Relogio = {
  agora: string
  simulado: boolean
  adiantado_min: number
  proximo_lembrete: string | null
  envio_automatico: boolean
}

export type ConfigAniversario = { ativo: boolean; texto: string; hora: string; previa: string; limite: number }

export type Usuario = {
  id: string
  email: string
  nome: string | null
  super_admin: boolean
  trocar_senha: boolean
  foto_versao: number | null
  clinicas: { clinic_id: string; papel: 'clinic_admin' | 'reception' }[]
}

// ---------------------------------------------------------------- admin geral (7B)
export type AdminClinica = {
  id: string
  /** D55: clínica de apresentação da plataforma (no máximo uma) */
  apresentacao: boolean
  name: string
  phone: string
  slug: string
  status: 'ativa' | 'suspensa'
  timezone: string
  address: string | null
  created_at: string
  nome_assistente: string
  whatsapp_sessao: string | null
  whatsapp_status: string | null
  whatsapp_numero: string | null
  site_publicado?: boolean
  dominio_site?: string | null
  conversas_mes: number
  usuarios: number
}

export type InstrucoesDns = {
  alvo_cname: string | null
  cloudflare_proxy?: boolean
  ip_servidor: string | null
  ips_servidor: string[]
  eh_subdominio: boolean
  eh_ddns?: boolean
  registro_recomendado: 'CNAME' | 'A'
  nome_registro: string
  valor_recomendado: string
}

export type VerificacaoDns = {
  dominio: string
  resolvido: boolean
  apontado: boolean
  https_ativo?: boolean
  ips_encontrados: string[]
  instrucoes: InstrucoesDns
  mensagem: string
}

export type DominioSiteAdminInfo = {
  slug: string
  publicado: boolean
  url_padrao: string
  dominio_proprio: string | null
  url_propria: string | null
  dns: InstrucoesDns
}

export type UsuarioClinica = {
  id: string
  email: string
  nome: string | null
  papel: 'clinic_admin' | 'reception'
  ativo: boolean
  senha_provisoria: boolean
}

export type SessaoWaha = { sessao: string; status: string; numero: string | null; webhooks: string[]; clinic_id: string | null; clinica: string | null }

/** Etapa 31 (D122–D124): servidor e webhook da clínica, mesmo com o WhatsApp desligado */
export type ConexaoWhatsapp = {
  numero_cadastrado: string | null; servidor_proprio: boolean; servidor_url: string | null; chave_final: string | null
  webhook_url?: string; webhook_exclusivo?: boolean; webhook_pronto?: boolean
}

export type StatusWhatsapp = { provedor?: 'waha' | 'meta' } & (
  | { ligado: false; conexao: ConexaoWhatsapp }
  | { ligado: true; conexao: ConexaoWhatsapp; sessao: string; status: string; numero: string | null; ativo: boolean; webhooks?: string[]; webhook_ok?: boolean; erro?: string }
)

/** Etapa 36 (D131): WhatsApp oficial (Meta) da clínica, sem segredos */
export type EstadoMeta = {
  provedor: 'waha' | 'meta'
  phone_number_id: string | null
  waba_id: string | null
  token_final: string | null
  tem_app_secret: boolean
  webhook_url: string | null
  verify_token: string | null
}

export type ModeloMeta = { nome: string; categoria: 'UTILITY' | 'MARKETING'; tipos: string[]; situacao: string; motivo: string | null }
export type ModelosMeta = { modelos: ModeloMeta[]; aprovados: number; total: number }

export type UsoClinica = {
  id: string
  name: string
  status: string
  conversas: number
  mensagens_recebidas: number
  respostas_ia: number
  tempo_medio_s: number | null
  falhas_ia: number
  automaticas_enviadas: number
  consultas_pela_ia: number
  tokens_ia: number
  custo_clinica_usd: number
  custo_plataforma_usd: number
}

export type Plataforma = {
  ambiente: string
  modelo_ia: string
  ia_configurada: boolean
  waha_servidor: string | null
  waha_configurado: boolean
  webhook_assinado: boolean
  endereco_publico: string | null
  mensagens_automaticas: boolean
  modo_teste_numeros: number | null
  supabase: string | null
  transcricao_configurada: boolean
}

// ---------------------------------------------------------------- configurações da clínica (7C)
export type PerfilClinica = {
  nome: string; telefone: string; endereco: string | null; slug: string; telefone_urgencia: string | null; sobre: string | null
  maps_url: string | null; maps_url_padrao: string | null; orientacao_primeira_visita: string | null
  segmento: string; termos: Termos; termos_proprios: TermosEditaveis; termos_do_segmento: TermosEditaveis; lembrete_discreto: boolean
}
export type PausaDia = { inicio: string; fim: string }
export type DiaHorario = { weekday: number; nome: string; ativo: boolean; inicio: string; fim: string; pausas: PausaDia[] }
export type Horarios = { dias: DiaHorario[]; profissionais_com_horario_proprio: string[] }
export type ConsultaAfetada = { id: string; quando: string; paciente: string | null; profissional: string }
export type ProcedimentoCfg = {
  id: string
  nome: string
  descricao: string | null
  duracao_min: number
  preco_centavos: number | null
  ativo: boolean
  ia_pode_marcar: boolean
  profissionais: string[]
  consultas_futuras: number
}
export type Folga = { id: string; professional_id: string | null; inicio: string; fim: string; motivo: string | null }
export type ProfissionalCfg = {
  id: string
  nome: string
  /** Etapa 28 (D110): excluído com histórico — fica inativo e escondido da lista */
  arquivado: boolean
  especialidade: string | null
  /** Etapa 11: aparecem no site da clínica */
  bio: string | null
  foto_versao: number | null
  cor: string | null
  ativo: boolean
  procedimentos: string[]
  horario_proprio: boolean
  folgas: Folga[]
}
/** Etapa 10A: IA da clínica. A chave nunca vem do servidor, só os 4 últimos caracteres. */
export type ProvedorIa = 'google' | 'openai' | 'opencode' | 'openrouter'
export type IaClinica = {
  provedor: ProvedorIa | null
  modelo: string | null
  tem_chave: boolean
  chave_final: string | null
  usa_plataforma: boolean
  pergunte_liberado: boolean
  atualizado_em: string | null
  origem: 'clinica' | 'plataforma' | null
  chave_ilegivel: boolean
  modelo_aprovado: boolean
  plataforma: { configurada: boolean; modelo: string | null }
  provedores: { id: ProvedorIa; nome: string; onde: string; modelos_aprovados: string[] }[]
}
export type TesteIa = { ok: boolean; ms?: number; resposta?: string; detalhe?: string }

/** Issue #7: ativação e chave de transcrição de áudio do WhatsApp por clínica. */
export type ProvedorTranscricao = 'openai' | 'groq' | 'outro'
export type TranscricaoClinica = {
  aceitar_audio: boolean
  ativa: boolean
  origem: 'clinica' | 'plataforma' | null
  modo: 'chave_propria' | 'ia_openai' | 'plataforma' | null
  provedor: ProvedorTranscricao
  modelo: string
  base_url: string
  tem_chave: boolean
  chave_final: string | null
  chave_ilegivel: boolean
  reaproveitar_ia: boolean
  ia_openai_disponivel: boolean
  plataforma_configurada: boolean
  max_segundos: number
  provedores: { id: ProvedorTranscricao; nome: string; onde: string; modelos: string[]; padrao: string }[]
}

export type AssistenteCfg = {
  nome_assistente: string
  tratamento: 'você' | 'senhor(a)'
  mostrar_precos: boolean
  aceitar_audio: boolean
  jeito_clinica: string
  antecedencia_min_horas: number
  horizonte_dias: number
  aviso_cancelamento_horas: number
  limite_consultas_futuras: number
  confirmar_automatico_horas: number
  faltas_limite: number
  faltas_janela_dias: number
  lembrete_hora: string
}

/** Configurações › Canais (D79): o WhatsApp visto pela clínica, sem dados técnicos */
export type CanalWhatsapp = {
  ligado: boolean
  situacao: 'conectado' | 'qr' | 'iniciando' | 'parado' | 'falhou' | 'sem_resposta' | 'sem_whatsapp' | 'desconhecido'
  numero: string | null
  isis_pausada: boolean
  provedor?: 'waha' | 'meta'
}

/** Sino (Etapa 19, D81–D83). situacao = some sozinha quando resolvida; o resto cada pessoa marca como lida. */
export type Notificacao = {
  chave: string
  tipo: 'humano' | 'whatsapp' | 'marcada' | 'remarcada' | 'cancelada' | 'confirmada' | 'falhou' | 'resposta_falhou' | 'ia'
    | 'tratamento_pedido' | 'tratamento_previsao' | 'faltou_sessao' | 'presenca'
  titulo: string
  texto: string
  quando: string
  situacao: boolean
  lida: boolean
  paciente: { id: string; name: string | null; phone: string } | null
  consulta_id: string | null
  dia: string | null
}
export type Notificacoes = { itens: Notificacao[]; contador: number; aguardando: number }

/** Etapa 21 (D90): tags automáticas do cliente */
export type TagCliente = { codigo: 'novo' | 'recorrente' | 'em_tratamento' | 'aguardando' | 'particular' | 'convenio' | 'a_definir'; rotulo: string; procedimento?: string }

/** Etapa 21 (RN-TR): tratamento em andamento */
export type MotivoEspera = 'protetico' | 'exame' | 'cicatrizacao' | 'outro'
export type Tratamento = {
  id: string
  patient_id: string
  service_id: string
  professional_id: string | null
  procedimento: string
  profissional: string | null
  sessoes_previstas: number | null
  intervalo_dias: number | null
  orientacao: string | null
  status: 'em_andamento' | 'aguardando' | 'concluido' | 'interrompido'
  motivo_espera: MotivoEspera | null
  motivo_texto: string | null
  previsao: string | null
  volta_em: string | null
  status_desde: string
  realizadas: number
  marcadas: number
  ultima_sessao: string | null
  proxima_sessao: string | null
  /** Etapa 26: confirmação e lembrete ligados (D106) e horário fixo sem data para terminar (D105) */
  avisos_paciente: boolean
  horario_fixo: boolean
  serie_ate: string | null
}
export type TratamentosPaciente = {
  tratamentos: Tratamento[]
  tags: TagCliente[]
  /** D107: padrão do "a assistente manda confirmação e lembrete" pelo tipo de clínica */
  avisos_padrao: boolean
  /** só na resposta de "Abrir tratamento" quando as sessões foram marcadas junto */
  serie?: { marcadas: number; falhas: { inicio: string; motivo: string }[] }
}

/** Etapa 22 (RN-CV): convênios da clínica */
export type ConveniosClinica = { perguntar: boolean; convenios: { id: string; name: string; active: boolean }[] }
