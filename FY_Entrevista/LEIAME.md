# FY Soluções — Convites de Entrevista (WhatsApp)

Programa para **convidar candidatos para entrevista pelo WhatsApp** e **responder sozinho** às dúvidas deles.
Gratuito: usa o WhatsApp Web no Chrome (sem API paga e sem inteligência artificial — o bot segue regras fixas).

---

## 1. Instalar (em qualquer PC com Windows)

Precisa de: **Windows 10/11**, **Google Chrome** instalado e o celular do WhatsApp que vai enviar.

1. Extraia o zip numa pasta qualquer.
2. Dê dois cliques em **`INSTALAR.bat`**. Ele:
   - instala em `%LOCALAPPDATA%\FY Entrevista` (não precisa de administrador);
   - cria atalhos na **Área de Trabalho** e no **Menu Iniciar**;
   - pergunta se deve **abrir sozinho quando o computador ligar** (recomendado: S);
   - abre o programa.
3. Primeira vez: aba **Envio** → **Conectar todos** → leia o QR Code com o celular.
4. Veio de outro PC? **Configurações → Restaurar backup** (o backup é feito no PC antigo em Configurações → Fazer backup).

- **Atualizar** para uma versão nova: rode o `INSTALAR.bat` da versão nova. Planilha, configurações, textos e login
  do WhatsApp são **mantidos**.
- **Desinstalar**: `DESINSTALAR.bat` (só apaga os dados se você digitar APAGAR).
- **Gerar o .exe de novo** (depois de mudar o código): instale o Python 3.13 (python.org, marque *Add to PATH*)
  e dê dois cliques em **`GERAR_PROGRAMA.bat`**.

Arquivos que o programa cria sozinho na pasta de instalação:

| Pasta/arquivo | O que é |
|---|---|
| `candidatos\candidatos.xlsx` | A planilha de candidatos (abre no Excel) |
| `candidatos\bot_memoria.json` | O que o bot já respondeu (não apague) |
| `candidatos\piloto.json` | Estado dos aparelhos e **histórico de quedas/banimentos** |
| `candidatos\verificados.json` | Convites já conferidos |
| `perfil_whatsapp\` | Login do WhatsApp de cada aparelho. **Não compartilhe**: dá acesso ao WhatsApp |
| `textos\` | Convites e respostas (edite pela aba **Mensagens**) |
| `relatorios\` | Relatório diário de envios, log de tudo e prints de erro |
| `config_entrevista.json` | Configurações (edite pela aba **Configurações**) |

---

## 1.1 Piloto automático (o app trabalhando sozinho)

Com o **🤖 Piloto automático** ligado (aba Envio, já vem ligado), o programa:

- **abre junto com o Windows** e fica **perto do relógio** (ícone laranja **FY**). Fechar a janela no X **não** desliga:
  ele continua rodando. Para sair de vez: botão direito no ícone FY → *Sair de vez*;
- **conecta os aparelhos sozinho** e reabre o Chrome se alguém fechar;
- **liga o bot** e **envia a fila sozinho** no horário de envio (respeitando limite, intervalo e pausas);
- se a **internet cair**, espera voltar e continua — nada é perdido;
- se o **PC ficar desligado**, quando ligar ele responde quem escreveu nesse tempo e continua os envios;
- **avisa** (notificação do Windows + faixa no topo do app) quando **a fila está vazia ou acabando**
  ("faltam números para a seleção de terça-feira, 01/12"). Configurações → Automação → *Avisar quando a fila tiver menos de X*.

Se você clicar em **⏹ Parar envio**, o piloto **não** recomeça sozinho até você clicar em **▶ Enviar convites** de novo.

### Banimento / WhatsApp desconectado
Quando um aparelho é **banido ou desconectado**, o WhatsApp Web volta a pedir o QR Code. O programa:
1. **grava a queda** (hora, motivo e quantos convites aquele aparelho tinha mandado no dia) — veja em
   **Envio → Histórico de quedas**;
2. **avisa** (notificação + faixa) e **para de usar** aquele aparelho (os outros continuam);
3. o candidato que estava sendo enviado **não vira ERRO**: volta para a fila;
4. deixa a janela do Chrome **com o QR Code sempre válido** (recarrega a cada 5 min).

Quando o número for liberado: abra o WhatsApp no celular → **Aparelhos conectados → Conectar um aparelho** → leia o
QR Code da janela do Chrome desse aparelho. **O envio recomeça sozinho**, de onde parou.

---

## 2. Uso do dia a dia

Todas as abas rolam para baixo (barra à direita ou rodinha do mouse) quando a tela é pequena.
Em cima de uma lista ou caixa de texto que tem mais conteúdo, a rodinha rola essa lista.

### Aba **Envio** (a primeira)
1. O cartão laranja mostra a **próxima entrevista** — calculada sozinha: a próxima **terça ou quinta** a partir de amanhã.
   (segunda → terça · terça/quarta → quinta · quinta a domingo → terça seguinte)
2. A lista **APARELHOS** se atualiza sozinha a cada 10 s: 🟢 conectado · 📤 enviando/respondendo ·
   🟠 precisa ler o QR Code · 🔴 aviso de banimento · ⏳ carregando · ⚪ Chrome fechado (o piloto reabre).
   **Conectar todos**: abre um Chrome para cada aparelho. Na 1ª vez de cada aparelho aparece um QR Code:
   no celular, WhatsApp → ⋮ → **Aparelhos conectados** → **Conectar um aparelho** → aponte para a tela.
   Depois disso o login fica salvo. **Não feche essa janela do Chrome** enquanto usa o programa.
3. **▶ Enviar convites**: manda o convite para todo mundo da fila.
   - **Antes de começar**, ele **confere os envios anteriores** (últimas 48 h): abre cada conversa marcada ENVIADO no
     aparelho que enviou e vê se o convite está lá. O que ficou em **rascunho**, com **erro** ou no **reloginho**
     **volta para a fila sozinho**; se ele só não achou o convite, **não reenvia** (anota em OBS para você conferir). Linhas com ERRO também voltam (uma vez). Botão **🔎 Verificar envios anteriores**
     faz essa conferência quando você quiser. (Dá para desligar em Configurações → Avançado.)
   - Cada envio é conferido: espera a conversa carregar, cola o texto, confere que entrou inteiro, clica em **Enviar**
     e só segue quando a mensagem aparece na conversa. Se não sair, **apaga o rascunho**, põe o número no **fim da fila**
     e tenta mais uma vez. Se falhar de novo, marca **ERRO**.
   - **Controles**: **⏸ Pausar / ▶ Continuar** (segura onde está e continua a contagem de onde parou),
     **⏭ Pular espera** (manda o próximo agora, inclusive na pausa longa), **⏹ Parar envio**.
     A linha de status mostra o que ele está fazendo e a **contagem regressiva** do próximo envio.
   - O envio **não para sozinho por erro**: se o Excel estiver aberto ele avisa e continua; se um aparelho errar
     3 vezes seguidas ele descansa 5 min; se o WhatsApp cair ele espera até 10 min você reconectar.
   - **Nunca manda convite repetido**: antes de cada convite ele **olha a própria conversa no WhatsApp**. Se já existe
     um convite de entrevista nos últimos 15 dias (mesmo enviado por outra instalação, outro PC ou planilha antiga),
     ele **não manda de novo**: marca ENVIADO com a data do convite antigo e o **bot responde** o que o candidato
     mandou (ex.: o "2"). Além disso, o relatório do dia impede repetir se a planilha não conseguiu gravar.
     (Configurações: `dias_sem_repetir` no arquivo de configuração, padrão 15.)

### Aba **Candidatos** (fila de envio)
Tudo o que você coloca aqui **entra direto na fila** — não tem prévia nem botão extra.
- **📂 Importar planilha (Excel / CSV)**: use o **`MODELO_ENVIOS.xlsx`** — só uma coluna, **Numero**, um número por linha.
  (Também serve qualquer planilha com uma coluna chamada Numero, Telefone, Celular ou WhatsApp. Nome é opcional.)
- **Ou cole (Ctrl+V) no quadro**: uma lista de números (copiada do Excel, do bloco de notas, do WhatsApp...)
  ou a página de candidatos do InfoJobs/Indeed (Ctrl+A, Ctrl+C na página). Entra na fila no mesmo instante.
- Formatos aceitos: `81999991111`, `5581999991111`, `(81) 99999-1111`, `+55 81 9 9999-1111`, `99999-1111` (usa DDD 81)...
  Telefone fixo e CPF são ignorados. Número repetido não entra de novo.
- **Fila de envio**: mostra quem vai receber o convite e **por qual aparelho** (coluna "Vai pelo aparelho").
  **Remover selecionados** (ou tecla Delete), **🧹 Tirar repetidos**, **Limpar fila**, **Enviar convites agora**.
- **Fila dividida por aparelho (2 números):** ao começar o envio, a fila é dividida e cada candidato fica **reservado
  para UM aparelho** (gravado na coluna APARELHO). O outro número **nunca** manda para essa pessoa. Se der erro, tenta
  de novo **pelo mesmo aparelho**. Só passa para o outro aparelho quem nunca foi tentado e cujo aparelho caiu ou chegou
  no limite do dia. Números repetidos (duas vezes na fila, ou já convidados antes) saem da fila sozinhos no início do envio.
- Sem nome, o convite sai sem nome ("Oi, tudo bem por aí?" / "Olá! Tudo bem?").

### Aba **Atendimento** (bot)
- O bot responde em **20 a 40 s** (antes eram 3 a 5 min; quem estava no padrão antigo passou sozinho para o novo).
  Conversa em que o candidato falou por último é aberta mesmo que alguém já tenha lido no celular; conversa em que a
  última mensagem é nossa (✓✓) nem é aberta — por isso a conferência ficou bem mais rápida. Durante a conferência
  ao ligar, mensagens novas continuam sendo respondidas.

- **Ligar resposta automática** e deixe o programa aberto.
- O bot fica de olho nas conversas de **todos os números que receberam convite** (por 15 dias), mesmo que alguém
  já tenha lido a mensagem no celular, e **rola a lista inteira a cada minuto** para achar quem ficou lá embaixo
  (ex.: mensagens que chegaram com o programa fechado). Ele espera o tempo escolhido em Configurações
  (na hora / 1–2 min / 3–5 min) e responde à **última** mensagem do candidato. Se alguém da equipe responder pelo
  celular antes, ele não responde.
- Ele **nunca se desliga sozinho**: se o WhatsApp cair, fica esperando reconectar. Se não conseguir responder alguém
  3 vezes, coloca essa pessoa em **ATENDER** com o motivo — ninguém fica esquecido sem aviso.
- Quando alguém vai para ATENDER, o programa **apita** e o título da janela avisa.
- **Responder tem prioridade sobre convidar:** se um candidato está esperando resposta, o envio de convites para
  naquele aparelho até o bot responder (no máximo 10 min). No log aparece "💬 … respondo primeiro".
- **Ninguém fica sem resposta — conferência:** ao ligar o bot ele abre **todas** as conversas de quem recebeu convite
  e confere se a última mensagem é do candidato sem resposta. Se for, responde em 20–60 s. Depois continua conferindo
  sozinho (1 conversa a cada 20 s; cada conversa é reconferida a cada 30 min). Botão **🔎 Conferir todas as conversas
  agora** na aba Atendimento faz a varredura completa na hora. No log: "🔎 … estava SEM RESPOSTA".
- **Lista "⏳ Esperando resposta do bot"** (aba Atendimento): quem vai ser respondido e em quanto tempo.
- **Com 2 ou mais aparelhos**, o bot responde **pelo aparelho onde está a conversa** (antes podia tentar pelo outro e
  deixar o candidato sem resposta).
- **Convite que não está na planilha** (mandado por outro PC, versão antiga ou planilha apagada): quando a pessoa
  responde, o bot confere a conversa. Se achar um convite nosso dos últimos 15 dias, coloca o número na planilha como
  ENVIADO (OBS "Convite achado na conversa") e responde. No log: "📎 … o bot assumiu".

| Candidato manda | O bot faz | STATUS na planilha |
|---|---|---|
| `1`, "confirmo", "sim, vou" | Confirma com dia, hora, endereço e "procure o Eduardo" | CONFIRMADO |
| `2`, "não posso", "outra data" | Oferece a **próxima** data (ex.: terça → quinta). Se não puder de novo → equipe | REAGENDAR → ATENDER |
| `3`, "salário", "vaga" | Manda os benefícios e o horário de trabalho | — |
| `4`, "falar com alguém" | Avisa que a equipe vai responder | ATENDER |
| "endereço", "que horas", "o que levar" | Responde direto | — |
| `SAIR`, "não tenho interesse" | Despede e nunca mais manda mensagem | SEM_INTERESSE |
| Não entendeu 2 vezes | Avisa que a equipe vai responder e fica quieto | ATENDER |

- A lista laranja mostra quem precisa de uma pessoa (**ATENDER** e **REAGENDAR**). Responda pelo celular e depois use
  **Devolver ao bot**, **Marcar confirmado** ou **Não tem interesse** (Ctrl+clique seleciona vários).

### 📥 Caixa de respostas (aba Atendimento)
- Toda mensagem de candidato aparece aqui com a situação: **👤 Responda você** (o bot falhou 5 vezes, a pessoa pediu
  atendente, não entendeu, ou já confirmado escreveu de novo), **⏳ Bot vai responder em X min**, **✓ Bot respondeu**,
  **✍ Respondido por você**. Filtros: *Precisam de você* (padrão), *Com o bot*, *Tudo (3 dias)*. Atualiza a cada 5 s.
- Selecione o candidato e:
  - **💬 Abrir conversa no WhatsApp** (ou dois cliques): abre a conversa na janela do Chrome do aparelho certo.
  - **Responder daqui:** escolha uma *Resposta pronta* (já vem com a data e o nome dele) ou escreva, e clique **📤 Enviar**.
  - **✍ Já respondi pelo celular:** tira da lista; o bot não responde aquela mensagem.
  - **✅ Presença confirmada**, **↩ Devolver ao bot**, **🔕 Bot não fala mais** (status ATENDIDO), **❌ Sem interesse**.
- Erro ao responder não vai mais direto para você: o bot tenta de novo em 1, 2, 3 e 4 min (5 tentativas).
- **Depois que o candidato confirma (1) e o bot manda a confirmação, o bot não responde mais esse número.** Se ele
  escrever de novo, aparece na Caixa como "Responda você".
- O bot entende o número da opção escrito de vários jeitos: "Opção 3", "*3*", "Bom dia, 3", "número 2", "três", "3️⃣".

### Aba **Controle** (editar à mão)
- Tabela com **todos** os candidatos: procure por nome/número, filtre por situação e por data de entrevista, clique no
  título da coluna para ordenar. Mostra **Presenças confirmadas por data** no topo.
- Selecione e marque: **Convite enviado**, **Presença confirmada**, **Eu atendi (bot para)**, **Sem interesse**,
  **Voltar para a fila** (recebe o convite de novo). **✏ Editar** (ou dois cliques): nome, situação, data, obs.
- **Lançar à mão:** cole os números que você convidou ou confirmou pelo celular, escolha a situação e a data → Aplicar.
  Número que não está na planilha é acrescentado.
- **📄 Exportar lista (Excel):** exporta o que está filtrado (ex.: Status CONFIRMADO + data = lista de presença).
- **Entrevista: 🙋 Veio / 🚫 Faltou / ↺ Desmarcar:** depois da entrevista, selecione as pessoas e marque. Aparece na
  coluna **Veio?** e no dashboard do RH (lá também dá para marcar; vale a marcação mais recente).

### Aba **Controle**: mandar mensagem você mesmo
- Selecione UM candidato → quadro **📤 MANDAR MENSAGEM PARA O SELECIONADO**: escolha a mensagem pronta (convite,
  informações da vaga, confirmação, endereço, indique um amigo...) ou escreva, confira e clique **📤 Enviar**.
  Mostra a última mensagem do candidato. Vai pelo aparelho que conversa com ele, e o bot não responde de novo a
  mesma mensagem. Convite mandado assim marca o candidato como ENVIADO.

### Aba **Controle**: 🎉 Feriado (remarcar um dia inteiro)
- Botão **🎉 Feriado: remarcar um dia inteiro**: escolha o dia do feriado e o novo dia (sugere a próxima terça/quinta).
  Mostra quantos serão avisados e a mensagem antes de confirmar.
- Quem estava **Convite enviado**, **Presença confirmada** ou **Pediu outra data** naquele dia: muda a data, volta
  para **Convite enviado** e recebe o aviso no WhatsApp (um por vez, ~15 s entre cada). Respondendo **1**, o bot
  confirma na data nova; **2**, oferece a data seguinte.
- **Atender / Eu atendi**: só muda a data (fale você com eles). **Sem interesse**: fica de fora.
- Se o aviso não sair para alguém, ele vai para **Atender** para você falar à mão.
- O dia fica marcado como feriado: o programa não convida nem remarca mais ninguém para ele.
- O WhatsApp precisa estar conectado (aba Envio). Texto do aviso: `textos/respostas.json`, chave `aviso_feriado`.

### 🤖 IA Gemini (lê toda resposta escrita)
- **Configurações → 🤖 IA GEMINI**: marque **Ligar a IA Gemini**, cole a chave e clique **Testar**, depois **Salvar**.
- **Chave grátis:** entre em `aistudio.google.com/apikey` com uma conta Google → **Create API key** → copie.
- Só entra quando o bot de regras **não entende**. Se a IA vê que a pessoa confirmou, quer outra data ou quer sair,
  o programa usa os próprios textos (datas certas). Para dúvidas, a IA escreve a resposta com os dados da vaga.
  Se pedir uma pessoa ou a IA não souber, vai para **Atender**.
- Se a IA falhar (sem internet, chave errada, limite do plano grátis), o bot segue como antes.
- Vão para o Google só as últimas mensagens da conversa e o primeiro nome (nunca o telefone nem a planilha).
- **Controle → ✨ Sugerir com IA:** escreve uma resposta para a última mensagem do candidato selecionado; você
  confere e clica **📤 Enviar**.

### 🤖 IA Gemini
- Ligue em **Configurações → 🤖 IA GEMINI**, cole a chave e clique **Testar**. Ligada, ela lê toda resposta
  escrita do candidato (dúvidas, "chego atrasado", "pode ser outro dia"...). Respostas "1", "2", "3" usam a regra fixa.

### 💬 Caixa de entrada (aba Controle, no topo)
- Lista quem escreveu e está **sem resposta**, o mais antigo primeiro (vermelho = precisa de você,
  cinza = o bot vai responder). Atualiza sozinha a cada 20 s.
- Clique no candidato: aparece o que ele escreveu. Clique numa resposta pronta (Confirmação, Endereço, Outra data,
  Dia/horário, O que levar, Detalhes da vaga, Convite) ou em **✨ Sugerir com IA**, ajuste e clique
  **📤 Enviar e ir para o próximo**.
- **✍ Já respondi pelo celular** tira da lista. **⏭ Pular** vai para o próximo.
- **⚡ Bot responde todos agora**: com o bot ligado, ele responde de uma vez todos da lista.

### ⏻ Nada liga sozinho
- Abrir o programa NÃO liga mais o piloto nem o bot: ligue em **🤖 Piloto automático** ou **Ligar bot** quando quiser.
- Fechar a janela (X) fecha de verdade: para o bot e fecha o Chrome. (Para deixar rodando perto do relógio,
  ligue de novo em Configurações.)
- Bot ligado confere TODAS as conversas a cada 30 min, além da vigia contínua — ninguém fica para trás.

### ✋ Modo manual
- Botão **✋ Modo manual (vou usar o WhatsApp)** logo abaixo do cabeçalho. Ligado (faixa vermelha):
  bot, envio de convites, conferências, lembretes e piloto **param de mexer no Chrome** — você escreve à vontade.
- Mensagens que chegam nesse tempo ficam guardadas. Ao clicar **▶ Voltar ao automático**, o bot confere
  todas as conversas e responde só quem ainda não teve resposta (o que você já respondeu ele não repete).
- Esqueceu ligado? A cada 30 min aparece aviso no Windows.

### 🖼 Fotos da entrevista
- Aba **Mensagens → 🖼 Fotos da entrevista...**: adicione várias fotos (fachada, recepção, sala 1099, mapa...),
  dê um nome a cada uma e escolha **até 2 fotos** para cada mensagem: convite, confirmação de presença,
  resposta de endereço, lembretes e aviso de feriado. **Salvar** aplica.
- As fotos vão antes do texto. Se uma falhar, o texto vai mesmo assim e o log avisa.
- A imagem do convite das versões anteriores passa sozinha para a galeria (nome "Convite").

### 🔔 Lembrete da véspera
- **Configurações → 🔔 LEMBRETE DA VÉSPERA**: ligue e escolha a hora (ex.: 10:00). Precisa do bot ligado.
- Na **quarta** lembra quem tem entrevista na **quinta**; na **segunda**, quem tem na **terça**.
  - **Presença confirmada:** "amanhã é sua entrevista..." com endereço e recrutador.
  - **Convite enviado sem resposta** (pode desligar): lembra e pede 1 para confirmar ou 2 para outra data.
  - **No dia** (opcional): lembrete de manhã para os confirmados.
- Um lembrete por pessoa e por data (nunca repete, mesmo número em duas linhas), pula feriados, poucos por vez.
- Textos na aba **Mensagens → Respostas automáticas** (🔔). Fotos em **🖼 Fotos da entrevista**.
- **Mandar imagem para um candidato:** aba **Controle → 🖼 Imagem...** (pode ir com ou sem texto).
  Escolhendo "Convite de entrevista", a imagem do convite já vem junto.

### 🔎 Conferência dos envios
- **Antes de enviar:** confere os convites das últimas 48 h (como já era).
- **Depois de enviar:** no fim de cada envio, abre de novo as conversas da rodada e confere que o convite está lá.
- **Com o bot ligado:** a cada 20 min confere até 8 conversas dos convites das últimas 24 h.
- Convite que não chegou volta para a fila (vai no próximo envio, nunca duplica: antes de enviar ele olha a conversa).

### Convite (09/12/2026)
- O convite diz que a vaga é **Televendas da Vivo**, o endereço termina em **sala 1099** e o candidato deve
  **falar com o recrutador Eduardo**. Mude em **Configurações → Entrevista** (vaga, endereço, recrutador).
- O menu agora tem só **1, 2 e 3** (a opção 4 "Falar com uma pessoa" saiu). Quem responder 4 a um convite antigo
  ainda vai para **Atender**.
- Ao atualizar, textos de fábrica são trocados sozinhos; texto que você mudou fica, só perde a linha da opção 4.

### Linhas da planilha
- **Tirar da fila** e **Tirar repetidos** não apagam mais a linha: ela fica como **Tirado da fila** / **🧹 Repetido**.
  (Apagar mudava o número das linhas de baixo e o bot podia gravar no candidato errado.)
- Aparelho desconectado não segura mais a fila dele: quem nunca foi tentado passa para o aparelho conectado.
- Backup não leva a chave da IA, a senha do site nem o acesso à nuvem (cole de novo depois de restaurar).

### 🧹 Número repetido
- **Na hora de mandar cada convite**, o programa confere de novo se o número já está em outra linha que recebeu
  convite (mesmo escrito diferente) ou no relatório de envios. Se estiver, não envia e marca **🧹 Repetido**.
- Na aba **Controle**, mandar convite para quem já recebeu pede confirmação.
- No **Feriado**, o mesmo número em duas linhas recebe um aviso só.

### Indique um amigo
- O texto "👥 Conhece alguém que também está procurando emprego? Indique um amigo!..." vai no **convite** (antes do
  menu 1-3) e na **confirmação de presença**. Mude em **Mensagens → Respostas automáticas → Indique um amigo**.
  Apague o texto e salve para desligar.

### Rascunhos e contatos salvos com nome (correção dez/2026)
- **Rascunho:** antes de sair de qualquer conversa o programa apaga o texto que ele colou e não saiu. A cada 3 min ele
  procura conversas com "Rascunho:" na lista: convite que não saiu → **envia** (se a pessoa ainda não tem convite e
  estiver no horário); resposta do bot que não saiu → apaga e o bot responde de novo, certinho; rascunho igual a uma
  mensagem que já saiu → só apaga. Tudo aparece no log com 📝.
- **Contato salvo com nome no celular:** antes o bot não respondia (o topo mostra o nome, não o número) e depois de
  5 tentativas mandava para "Precisa de você". Agora responde quando abriu a conversa pelo número, e aprende o nome
  para achar a conversa na lista.
- Quem tinha ido para "Precisa de você" só porque o bot falhou volta sozinho para o bot (uma vez, ao ligar o bot).
  Quem pediu para falar com uma pessoa continua com você.

### Indicações (o candidato manda o número de um amigo)
- Se o candidato **escreve um número** na mensagem ("indico meu primo 81 99876-5432") ou **manda um contato**
  (cartão do WhatsApp), o número entra na **fila** com origem **Indicação** e OBS "Indicado por Fulano".
  O bot agradece ("Muito obrigado pela indicação!...") e, se a mensagem também tinha uma opção (ex.: "1"), responde
  as duas coisas. Número que já está na planilha não entra de novo.
- Cartão de contato: o programa clica em "Conversar" só para ler o número (não manda nada) e volta para a conversa.
  Se não conseguir ler, o candidato vai para **Precisa de você** com a OBS "Mandou contato indicado": abra a conversa
  e lance o número em **Controle → Lançar à mão** (origem Indicação na aba Candidatos).

### Outra data (só terças e quintas)
- Quem pede outra data recebe: "As entrevistas acontecem **somente às terças e quintas-feiras**... A próxima data
  disponível é ...". Se também não puder, responde 2 e recebe a data seguinte (ex.: terça → quinta → terça da outra
  semana → quinta da outra semana). Depois de 3 datas oferecidas, vai para você (Precisa de você).
- Os textos de fábrica antigos foram trocados sozinhos; texto que você mudou na aba Mensagens fica como está.

### Site para acompanhar de outro PC
- **Configurações → 🌐 Acompanhar de outro PC** → marque, salve. Aparece o link (ex.: `http://192.168.0.10:8787`)
  e a senha. No outro PC/celular **da mesma rede**, abra o link no navegador: usuário `fy` e a senha.
- Mostra ao vivo: enviados hoje, confirmaram hoje, na fila, esperando o bot, precisam de você, InfoJobs/Indeed/
  Planilha hoje, aparelhos e o log. Só mostra (não comanda). Telefones aparecem só com os 4 últimos números.
- Na primeira vez o Windows pode perguntar do firewall: **Permitir** (rede privada).

### ☁ Dashboard do RH na nuvem (Eduardo, de qualquer lugar)
- Site com login (Vercel + Supabase) com gráficos, filtros, **Veio/Faltou**, **Tela cheia** para o 2º monitor e
  **Relatório** (PDF, Excel ou texto para WhatsApp).
- O app **já vem conectado** ao dashboard (https://fy-entrevista-rh.vercel.app): não precisa configurar nada.
  Para conferir: **Configurações → ☁ Nuvem** mostra "✓ Nuvem atualizada às HH:MM" e o botão **Testar**.
  Dá para desligar ali (desmarque e salve).
- A cada 5 min o app manda **só o que mudou**: primeiro nome, 4 últimos números do telefone, origem, situação, datas,
  aparelho e quedas. **Nunca** o telefone inteiro, as conversas nem o login do WhatsApp.
- PC desligado ou sem internet: o dashboard mostra os dados até a última vez que o PC mandou e avisa. Quando o PC
  liga, atualiza tudo sozinho. O envio e o bot nunca param por causa da nuvem.

### Aba **Relatório** (de onde vieram)
- Cartões com o total de candidatos de **InfoJobs**, **Indeed**, **Planilha** e **Outros** (lançado à mão, achado na
  conversa...), com quantos foram convidados e quantos confirmaram.
- Tabela por origem: Total, Na fila, Enviados, Confirmou, %, Outra data, P/ você, Atendeu, Desistiu, Sem zap, Erro.
- **Período** pela data do convite: Tudo, Hoje, Últimos 7 dias, Últimos 30 dias, Este mês. A origem vem da coluna
  ORIGEM (escolha "InfoJobs"/"Indeed"/"Planilha" no campo origem ao importar).

### Painel de log (abas Envio e Atendimento)
- **Cores:** verde = convite enviado · azul = bot respondeu · marrom = resposta agendada · roxo = conferência achou
  alguém sem resposta · vermelho = problema/ATENDER · laranja = aviso do sistema.
- **Mostrar:** Tudo / Envios / Respostas do bot / Problemas / Avisos. **Procurar:** digite nome ou parte do número.
- Contadores da sessão (enviados, respondidos, achados, problemas), **Limpar tela** (não apaga o arquivo) e
  **Abrir log do dia** (arquivo completo em `relatorios\log_AAAA-MM-DD.txt`).
- O programa **não tira mais print da tela** quando o WhatsApp desconecta (e apaga os prints antigos da pasta relatorios).

### Aba **Mensagens**
- **Convite**: várias versões (o programa sorteia uma por envio — isso ajuda a não ser bloqueado). **+ Versão** copia a atual.
- **Benefícios**: o texto que entra no convite e na resposta da opção 3.
- **Respostas automáticas**: escolha a situação na lista e edite.
- **Pré-visualizar** mostra como fica para a candidata "Maria Silva". **Salvar mensagens** para valer.
- Marcadores (o programa troca sozinho):
  `{nome}` `{Dia_semana}` (Terça-feira) `{dia_semana}` (terça-feira) `{data}` `{hora}` `{endereco}` `{empresa}`
  `{recrutador}` `{vaga}` `{beneficios}` `{dias_texto}` (às terças e quintas-feiras, às 14h30)
- **Mantenha as linhas `1 -`, `2 -`, `3 -`, `4 -` no fim do convite**: o bot entende melhor quando o candidato responde pelo número.

### Aba **Configurações**
No topo: **💾 Salvar configurações (Ctrl+S)** — o aviso "● Há alterações não salvas" acende quando você muda algo.
- **Entrevista**: empresa, vaga, endereço, quem procurar, **dias e horários** (`terca=14:30, quinta=14:30`),
  antecedência, data automática ou data fixa (para uma data especial).
- **Velocidade do envio**: escolha um nível pronto ou personalize:

  | Nível | Entre mensagens | Pausa longa | ≈ por hora |
  |---|---|---|---|
  | 🐢 Seguro | 90–180 s | 15–25 min a cada 8 | 16 |
  | ✅ Normal (recomendado) | 60–150 s | 10–20 min a cada 10 | 20 |
  | ⚡ Rápido | 30–60 s | 5–10 min a cada 15 | 43 |
  | 🚀 Muito rápido | 15–30 s | 3–5 min a cada 20 | 69 |

  O quadro laranja mostra **quanto tempo vai levar** (por hora, 10 e 30 convites, e a sua fila atual).
  Mais rápido = maior risco de bloqueio.
- **Resposta automática**: responder na hora (20–40 s), em 1–2 min, em 3–5 min ou personalizado; depois de quantas
  mensagens não entendidas passa para a equipe; por quantos dias acompanha os convidados.
- **Avançado**: arquivo da planilha, DDD padrão, estados aceitos, conferir envios anteriores antes de enviar.
- As configurações valem a partir do próximo envio.

---

## 3. Para o WhatsApp não bloquear o número

O WhatsApp comum não foi feito para envio em massa. O programa diminui o risco, mas **não existe risco zero**.
- **Limite por aparelho por dia** (aba Envio → Mudar limite). Número novo: comece com 10–15 e aumente aos poucos.
  O número da empresa já caiu com ~50 mensagens novas em um dia.
- **Mais aparelhos = mais envios com menos risco** (+ Novo aparelho). O envio reveza entre eles.
- **Espalhar no dia (padrão, recomendado):** os convites do dia são distribuídos pelo horário de envio, como uma pessoa
  faria, sem rajadas. Conta das 24 h com 2 aparelhos × 30 por dia e horário 08:00–19:00 (11 h): 60 convites por dia,
  1 a cada ~11 min no total, ou seja, cada número manda 1 a cada ~22 min. Das 19:00 às 08:00 nenhum convite sai, mas
  o bot continua respondendo quem escrever. A conta aparece em Configurações → Velocidade.
  Para desligar: desmarque "Espalhar os convites do dia" (volta para o intervalo de 60–150 s com pausas).
- O que mais derruba número: muitas mensagens para quem não tem você salvo, **denúncias/bloqueios**, rajadas (muitas em
  pouco tempo), texto sempre igual, número novo sem histórico e muita mensagem sem resposta. Por isso: limite diário,
  envio espaçado, 3 versões do convite, opção SAIR e responder rápido quem escreve.
- Várias versões do convite e a opção SAIR. **Denúncia de spam é o que mais derruba número.**
- Use números com histórico de conversa (não chips recém-ativados) e, se possível, WhatsApp Business.

---

## 4. Planilha `candidatos\candidatos.xlsx`

`NOME | TELEFONE | ORIGEM | STATUS | ENVIADO_EM | ULTIMA_RESPOSTA | OBS | DATA_ENTREVISTA | APARELHO`

- Recebem convite só as linhas com STATUS **vazio** ou **NOVO**.
- Para mandar de novo para alguém (ex.: deu ERRO): apague o STATUS da linha (o programa entende como reenvio de propósito).
- Tudo o que acontece fica em `relatorios\log_AAAA-MM-DD.txt`. Se algo der errado, mande esse arquivo para quem for ajudar.
- **Feche o Excel antes de enviar ou ligar o bot** — com a planilha aberta o programa não consegue gravar.

STATUS: `NOVO` · `ENVIADO` · `CONFIRMADO` · `REAGENDAR` · `ATENDER` · `SEM_INTERESSE` · `SEM_WHATSAPP` · `ERRO`

---

## 5. Problemas comuns

| Problema | O que fazer |
|---|---|
| Ligou junto com o Windows e não acho a janela | Ele começa escondido, trabalhando. **Abra o atalho FY Entrevista de novo**: a janela aparece (não abre uma segunda cópia). Ou clique no ícone laranja FY perto do relógio (pode estar na setinha ^). |
| "Não consegui abrir o Chrome" | Feche outras janelas do FY Entrevista e do Chrome desse aparelho e tente de novo |
| Pede QR Code de novo | O celular desconectou o aparelho. Leia o QR de novo |
| "Feche a planilha no Excel" | Feche o Excel e repita |
| Envio parou sozinho | Veja o quadro de mensagens: limite do dia, fim do horário ou WhatsApp caiu. Prints em `relatorios\` |
| Bot não responde | Confira: aparelho conectado, bot ligado, o número está na planilha como ENVIADO/CONFIRMADO/REAGENDAR, e espere 3–5 min |
| O WhatsApp mudou a página e algo parou | Peça ajuda a uma IA mandando o arquivo `GUIA_PARA_IA.md` (abaixo) |

---

## 6. Pedir ajuda a uma IA (Claude, ChatGPT etc.)

Abra uma conversa nova e **anexe**: `GUIA_PARA_IA.md` + o(s) arquivo(s) `.py` do assunto + a mensagem de erro ou o print.
Exemplo de pedido:
> "Este é o sistema FY Entrevista (guia anexo). Quero que o bot também responda quando o candidato perguntar sobre
> estacionamento. O que mudo em `bot.py`?"

Nunca envie a pasta `perfil_whatsapp\` nem a planilha com dados de candidatos.
