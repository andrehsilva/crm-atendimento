-- Índices de performance para reduzir latência e evitar seq scans nas telas quentes
-- (Dashboard, CRM/Kanban, Clientes, Notificações e Histórico de conversas).
create index if not exists conversations_clinica_humano
  on conversations (clinic_id, last_message_at)
  where status = 'humano';

create index if not exists appointments_clinica_fim_ativos
  on appointments (clinic_id, ends_at)
  where status in ('agendada', 'confirmada');

create index if not exists patients_clinica_atividade_ativos
  on patients (clinic_id, last_activity_at desc)
  where archived_at is null;

create index if not exists outbound_clinica_agendadas
  on outbound_messages (clinic_id, scheduled_for)
  where status = 'agendada';

create index if not exists messages_conversa_recentes
  on messages (conversation_id, created_at desc);
