# Regras de negócio

Catálogo único. Cada regra tem código, status e **onde é garantida**:
- **Código** = backend/banco valida (não depende da IA).
- **Prompt** = orientação de comportamento da Ísis.
- **Config** = valor que cada clínica ajusta no admin.

Status: 🟡 proposta · ✅ aprovada · ❌ descartada. Para mudar uma regra, edite aqui e registre em `DECISOES.md`.

## Multi-tenant e identidade (RN-MT)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-MT-01 | Cada clínica tem um UUID interno estável. O telefone principal (E.164) é único e identifica a clínica para a operação; só o super admin pode trocá-lo pelo Admin geral. A troca preserva vínculos e dados existentes, não altera o número conectado ao WhatsApp, e é registrada na auditoria. | Código | ✅
| RN-MT-02 | Um paciente é identificado pelo par (clínica, telefone do paciente). O mesmo telefone em duas clínicas são dois pacientes distintos. | Código | ✅ |
| RN-MT-03 | Toda leitura/escrita é filtrada pela clínica da sessão. Nenhum dado cruza clínicas. | Código | ✅ |
| RN-MT-04 | Telefones são normalizados para E.164 antes de comparar (aceita +55, parênteses, traço, espaços; trata 9º dígito). | Código | 🟡 |
| RN-MT-05 | O telefone do paciente vem do canal (WhatsApp) ou do formulário (Web); nunca do que ele digita no meio da conversa. | Código | 🟡 |

## Agenda (RN-AG)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-AG-01 | Só se marca dentro do **horário de funcionamento da clínica** (por dia da semana, tela "Horários de Funcionamento") e do expediente do profissional (se tiver exceção), fora de pausas, feriados e bloqueios. Dentistas herdam o horário da clínica ou têm **horário próprio** (Configurações › Profissionais › Horário, D99: dias e até 2 faixas por dia, sempre dentro do horário da clínica); pausas por dia. Mudar o horário vale para marcações novas: as já marcadas fora dele continuam e são listadas antes de salvar. | Código | ✅ |
| RN-AG-15 | Escolha do dentista: se a clínica tem mais de um dentista que faz o procedimento, a Ísis **sempre pergunta** com quem (ou oferece "tanto faz"). Depois da 1ª consulta realizada, o dentista vira o **dentista de referência** do paciente e é sugerido primeiro (paciente pode trocar). | Código + Prompt | ✅ |
| RN-AG-14 | Procedimento desligado não é oferecido pela Ísis. Procedimento marcado como "só humano" (ex.: urgência) → Ísis encaminha para a recepção. | Código + Config | 🟡 |
| RN-AG-02 | Um profissional não pode ter duas consultas sobrepostas (restrição no banco). | Código | 🟡 |
| RN-AG-03 | Duração da consulta = duração cadastrada no procedimento (padrão 60 min). | Código + Config | ✅ |
| RN-AG-04 | Antecedência mínima para marcar: **2 h** (config). | Código + Config | 🟡 |
| RN-AG-05 | Horizonte máximo: **60 dias** à frente (config). | Código + Config | 🟡 |
| RN-AG-06 | Paciente só pode remarcar/cancelar **as próprias** consultas (mesmo telefone). | Código | 🟡 |
| RN-AG-07 | Cancelamento/remarcação com menos de **24 h** (config): Ísis permite, mas avisa a política da clínica e marca para a recepção ver. | Código + Config | 🟡 |
| RN-AG-08 | Limite de consultas futuras ativas por paciente: **2** (config) — evita "reservar a agenda toda". **Exceção:** sessões ligadas a um tratamento aberto não contam (RN-TR-08). | Código + Config | 🟡 |
| RN-AG-20 | **Aviso de horário já marcado (D133):** se o paciente já tiver qualquer atendimento futuro ativo e pedir para marcar um horário, a Ísis **avisa primeiro** qual horário já consta agendado (dia, hora, procedimento e profissional) e pergunta se quer **remarcar esse** ou **marcar outro além dele** (sem bloquear caso queira marcar outro dentro do limite). | Código + Prompt | ✅ |
| RN-AG-09 | Remarcar = cancelar a antiga + criar a nova numa única transação; se a nova falhar, a antiga continua. | Código | 🟡 |
| RN-AG-10 | Ísis oferece no máximo **3 opções** de horário por vez, priorizando o pedido do paciente (dia/turno/profissional). | Prompt + Código | 🟡 |
| RN-AG-11 | Antes de marcar/remarcar/cancelar, Ísis **resume e pede confirmação explícita**. Para não alongar a conversa, `preparar_agendamento` já roda na escolha do horário e agrupa numa mensagem só o resumo + o que faltar (nome completo e/ou convênio). O código só aceita `confirmar_acao` se o paciente respondeu depois do resumo (D132). | Prompt + Código (dois passos) | ✅ |
| RN-AG-12 | Status da consulta: `agendada` → `confirmada` → `realizada`; ou `cancelada` / `faltou`. Remarcar gera nova consulta ligada à antiga. **Presença (`realizada`) e falta (`faltou`) só a partir do dia da consulta**, no fuso da clínica (pedido do usuário, 20/11/2026). | Código | ✅ |
| RN-AG-16 | **Faltas repetidas (D91):** com **2 faltas** (status `faltou`) nos últimos **45 dias** (config; 0 desliga), a assistente não marca consulta nova: busca de horário e marcação são recusadas no código (`FALTAS_REPETIDAS`) e a conversa passa para a recepção, com o aviso fixo ao paciente. A recepção marca normalmente. Remarcar/cancelar consultas existentes continua permitido. | Código + Config | ✅ |
| RN-AG-17 | **Arrastar na agenda (D108/D109, Etapa 27):** a equipe arrasta uma sessão futura (agendada/confirmada) para outro horário/dia (na visão Dia, também para outro profissional), encaixando de 15 em 15 min. Antes de gravar, confirma "Mover de … para …?", com "avisar o paciente" marcado. Grava como remarcação (RN-AG-09, todas as regras); sem aviso, não sai a mensagem de remarcação, mas o lembrete da nova data continua. Não coube → nada muda e aparece o motivo. | Código | ✅ |
| RN-AG-18 | **Excluir profissional (D110/D111, Etapa 28):** só o administrador. Com consultas marcadas (agendada/confirmada no futuro), excluir ou desativar é recusado (`TEM_CONSULTAS_FUTURAS`) e a tela lista as consultas. Sem nenhuma consulta → apaga de vez; com histórico → arquiva (inativo, fora da lista; reativar desarquiva). | Código | ✅ |
| RN-AG-19 | **Já confirmada (D129, Etapa 34):** marcada ou remarcada — pela Ísis ou pela recepção — para dali a menos de **24 h** (config, 0 = desliga) entra como `confirmada` (CRM → Confirmado). Sem lembrete de confirmação; a mensagem da marcação (RN-MS-01) sai como comprovante, com "já está confirmada, não precisa confirmar". | Código + Config | ✅ |
| RN-AG-19 | **Arquivar/excluir contato (D112–D115, Etapa 29):** arquivar (toda a equipe) tira do CRM, de Clientes e dos "parados" do Dashboard; dados ficam; não arquiva quem tem consulta marcada. Excluir de vez só o administrador e só sem nenhuma consulta (conversa e mensagens vão junto). Arquivado que escreve de novo volta sozinho como "Novo contato". Sem arquivamento automático. | Código | ✅ |
| RN-AG-13 | Datas relativas ("quinta que vem", "amanhã") são resolvidas com a data/hora atual no fuso da clínica, e Ísis repete a data por extenso ("quinta, 19/11, às 14h"). | Prompt + Código | 🟡 |

## Atendimento e segurança da Ísis (RN-AT)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-AT-01 | Ísis **não diagnostica, não indica remédio nem dosagem**. | Prompt | 🟡 |
| RN-AT-02 | Sinais de urgência odontológica (rosto/pescoço inchado, febre com dor de dente, sangramento que não para, trauma com dente quebrado/arrancado, dificuldade para engolir ou respirar) → orientar atendimento imediato (telefone da clínica / pronto-socorro; **SAMU 192** se houver dificuldade para respirar ou engolir) e acionar humano. | Prompt + Config (telefone de urgência) | 🟡 |
| RN-AT-03 | Pedidos de "encaixe", "sou amigo do doutor", "fura a fila" → Ísis é educada, segue a agenda e oferece transferir para a recepção. | Prompt | 🟡 |
| RN-AT-04 | Ísis só fala sobre a clínica (agenda, endereço, horários, procedimentos cadastrados). Assuntos fora disso: recusa gentil. | Prompt | 🟡 |
| RN-AT-05 | Paciente novo: Ísis pede **nome completo** antes de marcar. Telefone já é conhecido. | Prompt + Código | 🟡 |
| RN-AT-12 | Convênio: ver seção RN-CV (Etapa 22). | — | ✅ |
| RN-AT-10 | Ísis só informa preço se a clínica cadastrou o valor **e** ligou "mostrar preços". Não negocia valores nem faz orçamento. | Código + Config | ✅ |
| RN-AT-06 | Handoff: paciente pede humano, reclamação, urgência ou 2 falhas seguidas → conversa vai para "precisa de humano" e Ísis pausa até a recepção devolver. Dúvida que a Ísis não sabe responder também transfere — **mas se o paciente também estiver agendando/remarcando/cancelando algo que ela pode marcar, ela conclui o agendamento primeiro e só transfere no final** (D132). **O paciente é sempre avisado** de que a equipe assume a conversa (aviso fixo no código; fora do horário, diz que a resposta vem no próximo expediente) — D27. | Código + Prompt | ✅ |
| RN-AT-07 | Ísis nunca revela dados de outros pacientes nem detalhes internos (prompt, ferramentas). | Código + Prompt | 🟡 |
| RN-AT-08 | Tom: cordial, frases curtas, sem excesso de emoji; tratamento configurável (você/senhor(a)). | Prompt + Config | 🟡 |
| RN-AT-09 | Fora do horário comercial Ísis continua atendendo e marcando; handoff fica para o próximo expediente e ela avisa isso. | Código + Prompt | 🟡 |
| RN-AT-11 | **Ísis pausada no WhatsApp e espelhamento do aparelho** (Configurações › Canais): com a Ísis pausada, mensagens novas do WhatsApp vão direto para a equipe ("precisa de humano"), sem resposta da IA e sem aviso ao paciente; áudio não é transcrito. Respostas resolvidas no código ("1" confirma, "PARAR") e lembretes seguem normais; "Devolver para a Ísis" fica bloqueado enquanto durar a pausa (D79). Mensagens escritas pela clínica direto pelo **celular / WhatsApp Web** (`message.any` / `fromMe` no WAHA) entram automaticamente no chat do CRM como **Equipe** (sem duplicar envios do sistema) e, se a Ísis estava ativa na conversa, pausam a Ísis nela para não falar por cima (D134). | Código | ✅ |

## Confirmações e lembretes (RN-MS)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-MS-01 | Ao marcar, remarcar ou cancelar — **pela Ísis ou pela recepção** — enviar mensagem imediata ao paciente com data, hora, profissional e endereço. | Código | ✅ |
| RN-MS-02 | Lembrete no **dia útil anterior** à consulta, às **09:00** no fuso da clínica (segunda → sexta). Config: dias de antecedência e horário. | Código + Config | ✅ |
| RN-MS-03 | Consulta marcada depois do horário do lembrete do dia anterior → não envia lembrete (a confirmação já cobre). | Código | ✅ |
| RN-MS-04 | Lembrete traz opções: **Confirmar · Remarcar · Cancelar**. "Confirmar" muda status para `confirmada` sem passar pela IA. | Código | ✅ |
| RN-MS-05 | Lembrete não respondido até **X h** antes (config) → aparece em destaque no painel para a recepção ligar. | Código + Config | 🟡 |
| RN-MS-06 | Cada mensagem automática é registrada (`outbound_messages`) com status: `agendada`, `enviada`, `entregue`, `lida`, `falhou`. | Código | ✅ |
| RN-MS-10 | **Entregue/lida** (D85): vem do WhatsApp (evento `message.ack`: 2 = entregue, 3 ou 4 = lida). Vale para mensagens automáticas e para respostas da Ísis/equipe na conversa. Só avança (enviada → entregue → lida), nunca volta; o aviso de uma sessão só mexe em mensagens da clínica dona da sessão. | Código | ✅ |
| RN-MS-11 | **Tela Mensagens (D130, Etapa 35):** padrão últimos 7 dias (30 e 90 opcionais), fila sempre visível; filtro por cliente mostra todo o histórico dele; resumo por disparo em massa (campanha / aniversários) com enviadas, entregues, falharam e na fila. | Código | ✅ |
| RN-MS-07 | Se a consulta for cancelada/remarcada, lembretes pendentes dela são cancelados. | Código | ✅ |
| RN-MS-08 | WhatsApp oficial: fora da janela de 24h só se envia por **template aprovado**. | Código | 🟡 |
| RN-MS-09 | Não enviar mensagens automáticas entre **21h e 08h** (config). | Código + Config | ✅ |

## Painel operacional (RN-PN)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-PN-01 | Agenda da semana atualiza em tempo real em todas as telas abertas da clínica. | Código | 🟡 |
| RN-PN-02 | Kanban (CRM) com 4 colunas **provisórias**: `Novo Contato` · `Agendados` · `Confirmado` · `Cancelados`. Sem gestão de orçamento. | Código | ✅ |
| RN-PN-03 | Ações manuais da recepção passam pelas mesmas validações da Ísis (RN-AG). | Código | 🟡 |
| RN-PN-04 | Toda mudança em consulta registra quem fez (Ísis, recepção, paciente via botão) e quando. | Código | 🟡 |
| RN-PN-05 | Arrastar card: para `Agendados` abre formulário de marcação; para `Cancelados` pede confirmação e cancela a consulta; outros movimentos só mudam a etapa. Tudo vai para o histórico. | Código | 🟡 |
| RN-PN-06 | Card mostra "Atendimento automático" (Ísis respondendo) ou "Atendimento manual" (humano assumiu). | Código | ✅ (layout) |
| RN-PN-07 | Tags do cliente **automáticas** — ver RN-TR-11 (D90, substitui D20). | Código | ✅ |
| RN-PN-08 | "Parado há Xh" = tempo desde a última mensagem ou mudança de etapa; fica vermelho acima de **24h** (config). | Código + Config | 🟡 |
| RN-PN-09 | Etapas movem sozinhas: 1ª mensagem → Novo Contato; consulta marcada → Agendados; confirmada → Confirmado; cancelada → Cancelados. Remarcar volta para Agendados. | Código | 🟡 |
| RN-PN-10 | **Sino de notificações** (D81): conversa aguardando atendimento humano · WhatsApp desconectado · consulta marcada, remarcada ou cancelada **pela Ísis** · paciente confirmou · mensagem automática ou resposta que não saiu · gasto da IA em 80%/100%. Etapa 21: também paciente perguntou do tratamento aguardando · previsão vencida · faltou a uma sessão de tratamento. Acontecimentos dos últimos 7 dias. Nada é gravado como notificação: tudo sai do histórico que o sistema já tem. | Código | ✅ |
| RN-PN-13 | **Registrar presença:** consulta que já terminou (até 30 dias) e continua agendada/confirmada vira situação no sino ("Registrar presença: Fulano"); clicar abre a agenda no dia com a consulta; some quando marcam Compareceu/Faltou ou cancelam (pedido do usuário, 22/11/2026). | Código | ✅ |
| RN-PN-11 | Situações ("aguardando humano", "WhatsApp desconectado", "registrar presença") **somem sozinhas** quando resolvidas e não se marcam como lidas; o resto cada pessoa marca como lida, uma a uma ou todas (D82). Contador = situações abertas + não lidas. | Código | ✅ |
| RN-PN-12 | Som curto **só quando aumenta** o número de conversas aguardando a equipe (não toca ao abrir o painel); o número aparece no título da aba do navegador (D83). Toda ação que salva algo mostra um aviso de confirmação no canto da tela (D84). | Código | ✅ |

## Convênios (RN-CV) — Etapa 22

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-CV-01 | A clínica cadastra a **lista de convênios** que atende (Configurações › Convênios, só o administrador). Pode desligar a pergunta ("a clínica só atende particular"). | Código + Config | ✅ |
| RN-CV-02 | **Primeiro contato** = paciente sem nenhum atendimento realizado e sem convênio registrado. Só nesse caso a Ísis pergunta "convênio ou particular?" (junto com o fechamento do horário). **Não bloqueia o agendamento (D132):** se o paciente ainda não souber, quiser decidir depois ou só pedir para marcar, registra como `a_definir` ("Convênio a definir") e confirma normalmente. Paciente que já veio não é perguntado. | Código + Prompt | ✅ |
| RN-CV-03 | **Com lista:** o convênio dito pelo paciente é conferido no código contra a lista (sem diferenciar maiúsculas/acentos). Atendido → fica registrado. **Não atendido (D93):** a Ísis diz com gentileza e oferece o particular; com dúvida ou insistência, `chamar_humano`. | Código + Prompt | ✅ |
| RN-CV-04 | **Sem lista:** registra só "Convênio", "Particular" ou "A definir". | Código | ✅ |
| RN-CV-05 | **Onde fica (D94/D132):** no cadastro do paciente; a recepção edita; aparece como tag (Particular / nome do convênio / Convênio / Convênio a definir) e na conversa; vale até alguém mudar. | Código | ✅ |
| RN-CV-06 | **Carteirinha (D95):** a Ísis não pede. | Prompt | ✅ |

## Tratamentos (RN-TR) — Etapa 21

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-TR-01 | **Tratamento** = registro no paciente, criado pela equipe: procedimento, profissional, sessões previstas (opcional), intervalo em dias (ex.: 7) e **orientação para a assistente** (até 300 caracteres). Um paciente pode ter vários tratamentos, mas só **um aberto por procedimento**. | Código | ✅ |
| RN-TR-02 | Situações: `em_andamento` ⇄ `aguardando` (motivo: protético, exame, cicatrização ou outro; previsão opcional) → `concluido` ou `interrompido`. Só a equipe muda. Concluído/interrompido não reabre (abre-se outro). | Código | ✅ |
| RN-TR-03 | **Em andamento:** a Ísis pode marcar a próxima sessão do procedimento, sugerindo primeiro o mesmo profissional e o mesmo dia da semana/horário da última sessão. A consulta fica ligada ao tratamento. | Código + Prompt | ✅ |
| RN-TR-04 | **Aguardando (D87):** a Ísis marcar o procedimento do tratamento é **recusado no código** (`TRATAMENTO_AGUARDANDO`); ela explica e o sino avisa a equipe. Outros procedimentos seguem normais. A recepção pode marcar mesmo assim (ela decide). | Código | ✅ |
| RN-TR-05 | **Previsão vencida:** passou a data e continua aguardando → o sino avisa a equipe. O paciente não recebe nada sozinho. | Código | ✅ |
| RN-TR-06 | **Retomar (D88):** volta para `em_andamento` e põe na fila uma mensagem `tratamento` (texto editável, com {nome} e {clinica}); respeita silêncio noturno e limites de envio; o PARAR não bloqueia (é atendimento, como o lembrete). | Código | ✅ |
| RN-TR-07 | **Série (D89):** a recepção marca de 2 a 20 sessões de uma vez (a cada N dias, 7 = mesmo dia/horário da semana); cada data passa por todas as regras de agenda e as que não couberem aparecem com o motivo, sem derrubar as outras. Sem tratamento aberto do procedimento, a série **abre um** (se nada couber, não fica tratamento vazio). O paciente recebe **uma confirmação só** com todas as datas; cada sessão tem o seu lembrete. | Código | ✅ |
| RN-TR-08 | Sessões ligadas a um tratamento aberto **não contam** no limite de consultas futuras (RN-AG-08). | Código | ✅ |
| RN-TR-09 | **Falta numa sessão de tratamento:** o sino avisa "Fulano faltou à sessão X de N"; se o paciente escrever, a Ísis oferece remarcar. | Código | ✅ |
| RN-TR-10 | **Concluído:** a equipe informa "volta em X meses" (padrão = recall da clínica, D74); o recall usa essa data. Tratamento **aberto** nunca entra no recall. | Código | ✅ |
| RN-TR-12 | **Horário fixo (D105, Etapa 26):** ao abrir o tratamento, a equipe pode já marcar as sessões (mesmo dia/horário, semanal ou quinzenal). "Sem data para terminar" mantém sempre as próximas **8** marcadas (até o horizonte da agenda) e acrescenta as que faltam sozinho, só com o tratamento **em andamento**; continua da última data tentada (cancelada não volta). Encerrar cancela as futuras, sem mensagem. Cada data passa por todas as regras da agenda. | Código | ✅ |
| RN-TR-13 | **Lembrete por tratamento (D106/D107):** desligado → as sessões dele não geram confirmação nem lembrete (remarcação e cancelamento seguem avisados). Padrão pelo tipo de clínica (Psicanálise desligado). Ligar/desligar depois cancela ou agenda os lembretes das sessões futuras. | Código | ✅ |
| RN-TR-11 | **Tags (D90):** Novo (nenhum atendimento realizado) · Recorrente (2+ realizados) · Em tratamento · Aguardando (motivo) — calculadas, mostradas no CRM, em Clientes e na conversa; filtro em Clientes. | Código | ✅ |

## Resumo do dia do profissional (RN-RS) — Etapa 23

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-RS-01 | **Só recebe quem pediu (D97):** o administrador ativa no cadastro do profissional e informa o WhatsApp pessoal dele. Sai pelo WhatsApp da clínica. | Código + Config | ✅ |
| RN-RS-02 | **Quando (D98):** no horário do profissional (padrão 07:00), só em dia que a clínica abre e só se ele tiver consulta no dia; **uma vez por dia**, mesmo que a agenda mude depois. Não segue o silêncio noturno dos pacientes. | Código | ✅ |
| RN-RS-03 | **Conteúdo (D96):** consultas do dia (agendadas e confirmadas) com horário, **primeiro nome**, procedimento, "sessão X de N" quando é tratamento e ✅ confirmou / ⏳ a confirmar; pausas e horários livres. Nunca observação clínica, telefone ou convênio. | Código | ✅ |
| RN-RS-04 | Modo de teste (ENVIO_SOMENTE_PARA) vale também aqui; falha do WhatsApp tenta de novo até 3 vezes no mesmo dia. | Código | ✅ |

## Automações de relacionamento (RN-AU) — Etapa 25

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-AU-01 | **Ligar/desligar:** pós-consulta e retorno começam **desligados**; o administrador liga em Configurações › Aniversário e campanhas (textos editáveis com {nome}, {clinica}, {procedimento}). | Config | ✅ |
| RN-AU-02 | **Pós-consulta (D100, D101):** ao marcar "Compareceu", entra na fila "como você está?" para o dia seguinte às 10:00 (ajustável); uma por atendimento; procedimentos podem ficar de fora. A resposta vai para a Ísis. | Código | ✅ |
| RN-AU-03 | **Retorno (D102):** quando chega a data de voltar — "volta em" do último tratamento concluído ou X meses (padrão 6) desde o último atendimento — e a pessoa não tem nada marcado nem tratamento aberto, sai um convite às 10:00. Só para datas que venceram **nos últimos 30 dias** (ligar a automação não dispara para todo o histórico antigo; esses ficam no relatório de recall). | Código | ✅ |
| RN-AU-04 | **Sem resposta (D103):** se a pessoa não respondeu nem marcou, 15 dias depois sai um 2º convite; depois disso, para. | Código | ✅ |
| RN-AU-05 | Pós-consulta e retorno respeitam o **PARAR**, o silêncio noturno e os limites de envio; o retorno também usa o espaçamento das mensagens em massa (D70). | Código | ✅ |

## Perguntar à assistente (RN-PE) — Etapa 30

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-PE-01 | Só consulta: nada é criado, alterado ou apagado. Garantido pelo banco (papel `isis_leitura` só com SELECT nas visões do esquema `leitura` + transação só-leitura), não pela IA (D117). | Banco + Código | ✅ |
| RN-PE-02 | Só a clínica de quem pergunta: as visões filtram pela clínica gravada pelo backend a partir da sessão do usuário, numa tabela temporária que o papel de leitura não lê nem escreve (D117). | Banco + Código | ✅ |
| RN-PE-03 | Responde só sobre a plataforma; outro assunto → recusa educada. Dado inexistente (ex.: sexo) → diz que a plataforma não guarda (D117, Q105). | Código | ✅ |
| RN-PE-04 | Toda a equipe pode usar quando a clínica está liberada pelo admin geral (D118, D121). | Código | ✅ |
| RN-PE-05 | Conversa não é guardada; cada pergunta registra uso e custo, que entram no teto de IA da clínica (D119, D120). | Código | ✅ |

## Disparos (RN-DP)

| Código | Regra | Onde | Status |
|---|---|---|---|
| RN-DP-01 | Aniversário: se ativado, todo dia às **09:00** (config) envia a mensagem para pacientes com nascimento hoje; **1× por ano** por paciente. | Código + Config | ✅ |
| RN-DP-02 | Variáveis disponíveis: `{nome}` (primeiro nome), `{clinica}`; limite de **1000** caracteres; prévia com dados reais antes de salvar. | Código | ✅ |
| RN-DP-03 | Nascido em 29/02: em ano não bissexto recebe em 28/02. | Código | ✅ |
| RN-DP-04 | Paciente que responder "PARAR"/"SAIR" (ou marcado no cadastro) não recebe mais disparos; confirmações/lembretes de consulta continuam. | Código | ✅ |
| RN-DP-05 | ⏸ Mensagens programadas (ex.: férias coletivas): público filtrado, contagem e prévia; 1× por paciente. **Depois da 1ª versão** (D24). | Código | ⏸ |
| RN-DP-06 | Disparos só por WhatsApp e só para quem tem telefone válido; respeitam silêncio noturno (RN-MS-09). | Código | ✅ |
| RN-DP-07 | WAHA: no máximo **20 msgs/min** e **300/dia** por clínica (config), com intervalo aleatório — reduz risco de banimento. | Código + Config | ✅ |
| RN-DP-08 | API oficial: disparos usam **template aprovado**; sem template aprovado o disparo não é liberado. | Código | 🟡 |
| RN-DP-09 | Resposta a um disparo vai para a Ísis com o contexto da mensagem enviada. | Código | ✅ |
