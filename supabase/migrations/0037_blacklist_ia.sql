-- Issue #4: lista de bloqueio da IA (blacklist) — a assistente não responde a este contato;
-- as mensagens chegam normalmente para a equipe com notificação de contato aguardando.
alter table patients add column if not exists ia_bloqueada boolean not null default false;
