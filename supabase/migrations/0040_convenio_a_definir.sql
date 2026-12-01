-- Agendamento sem bloqueio de convênio (D132, RN-CV-02/RN-CV-05):
-- permite gravar "a_definir" quando a pessoa ainda não sabe se vai usar convênio ou particular.
alter table patients drop constraint if exists patients_convenio_check;
alter table patients add constraint patients_convenio_check
  check (convenio is null or convenio in ('particular', 'convenio', 'a_definir'));
