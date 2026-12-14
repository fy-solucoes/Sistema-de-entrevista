# Guia técnico do FY Entrevista (para uma IA ou programador)

Anexe este arquivo numa conversa nova com a IA, junto dos `.py` do assunto. Ele explica como o sistema funciona
para a IA não precisar adivinhar.

## O que é
App desktop Windows (Python 3.13 + Tkinter) da **FY Soluções** (call center, Recife-PE). Ele envia convites de entrevista
pelo **WhatsApp Web** (Selenium + Chrome, sem API oficial, sem custo) e responde aos candidatos com um **bot de regras fixas**
(sem IA). Os candidatos ficam num **Excel local**. O app é empacotado em `.exe` com PyInstaller (`GERAR_PROGRAMA.bat`).

Restrições do dono: tudo gratuito; nada de Google/Meta API; nada de IA no bot; visual laranja `#FF7A1A` + preto + branco;
tudo em português do Brasil, com mensagens simples para quem não é programador.

## Módulos
| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Telas Tkinter (abas Envio, Candidatos, Atendimento, Controle, Relatório, Mensagens, Configurações). Roda o trabalho pesado em threads e manda o log pela `queue` |
| `tema.py` | Cores, estilos ttk e cabeçalho com placar |
| `config.py` | `PADRAO` (valores padrão) + `config_entrevista.json`; `PASTA` = pasta do .exe |
| `entrevista.py` | Calendário: próxima data pelos `dias_entrevista` (`{"terca":"14:30","quinta":"14:30"}`), `seguinte()` para quem pede outra data, `dias_texto()`, `feriados()` |
| `textos.py` | Convites (`textos/convites.txt`, versões separadas por `\n---\n`), respostas (`textos/respostas.json`), benefícios (`textos/vaga_detalhes.txt`), `preencher()` troca os marcadores, `MENU` 1–3 (opção 4 saiu em 09/12/2026; `sem_opcao_4()` limpa textos salvos, mas "4" ainda vira ATENDER) |
| `planilha.py` | Excel `candidatos/candidatos.xlsx` com openpyxl. Colunas fixas `COLUNAS`; relê o arquivo se ele mudou no disco; trava com `RLock` |
| `importar.py` | Planilha/CSV (só a coluna Numero/Telefone é obrigatória; sem cabeçalho pega todo celular), lista de números colada, ou página do InfoJobs/Indeed (pega o nome acima do telefone). Tudo vai direto para a fila (`Planilha.adicionar`) |
| `telefone.py` | `achar_telefones()` acha só CELULARES (ignora fixo e CPF) em qualquer formato. |
| `telefone.py` (cont.) | `normalizar()` → `55DDDNÚMERO` com o 9. O WhatsApp mostra os números SEM o 9 extra (`+55 81 9992-7862`) e o `normalizar` corrige isso |
| `whatsapp_web.py` | Classe `WhatsApp` (um Chrome por aparelho, perfil em `perfil_whatsapp/<nome>`). Todas as ações passam por `self.lock` (RLock) |
| `motor.py` | `Envio` (thread que envia convites revezando aparelhos, com limites e pausas) e `Atendimento` (thread do bot) + `Memoria` |
| `bot.py` | `decidir(texto, status, nome, falhas, cfg, cfg_seguinte) -> Decisao(resposta, status, obs, contar_falha, nova_data)`. Função pura, regras por regex na ordem: SAIR → 4/pessoa → 2/reagendar → 1/confirmar → 3/info/endereço/horário/documentos → agradecimento → não entendeu |
| `aba_controle.py` | Aba Controle: tabela editável da planilha inteira, lançar à mão, exportar |
| `painel_web.py` | Site de acompanhamento (rede local, senha, telefones mascarados) |
| `sync_nuvem.py` | Dashboard do RH: `Sincronizador` (thread, a cada 5 min) chama `POST /rest/v1/rpc/ent_sincronizar` no Supabase via urllib; `Presencas` (Veio/Faltou em `candidatos/presenca.json`) |
| `aba_relatorio.py` | Aba Relatório: `contar(linhas, periodo)` por origem (`nome_origem` junta InfoJobs/Indeed/Planilha), só leitura |
| `tests/test_regras.py` | Testes unittest (bot, telefone, importação, calendário, planilha, textos e o laço do bot com um WhatsApp falso) |

## Como o bot (Atendimento) funciona
1. Monta a lista de **vigiados**: linhas com STATUS ENVIADO/CONFIRMADO/REAGENDAR enviadas há até `bot_dias_vigiando` dias.
2. Lê as conversas visíveis na lista lateral (`JS_LISTA`): título, `assinatura` (hora + prévia da última mensagem), não lida.
3. Se a assinatura de um vigiado mudou (ou ele tem não lidas), abre a conversa e lê as mensagens (`JS_MENSAGENS`).
   - O WhatsApp Web **não tem mais** as classes `message-in`/`message-out`. Para saber a direção, o código compara o
     remetente em `data-pre-plain-text` ("[15:51, 27/11/2026] +55 81 9992-7862: ") com o título da conversa e procura
     a marca `aria-label="Você:"` / ícone `tail-out` nas nossas mensagens.
4. Se a última mensagem recebida (depois da nossa última) não foi respondida (`chave` diferente de `ultima_recebida` na
   memória), agenda a resposta para daqui a `bot_espera_min`–`bot_espera_max` segundos (padrão 3–5 min).
5. Na hora, reabre a conversa **segurando o lock** (o envio não troca de conversa no meio), decide pela última mensagem com
   texto, confere se o número no topo da conversa é o do candidato e responde. Grava memória e planilha.
6. A memória (`candidatos/bot_memoria.json`) guarda por telefone: `assinaturas` (uma por aparelho), `aparelho` (onde está a
   conversa a responder), `ultima_recebida`, `responder_em`, `falhas` e `conferido_<aparelho>`.
7. `_responder_vencidos(wa)` só responde agendamentos do PRÓPRIO aparelho (`_aparelho_de`). Antes, com 2 aparelhos, o
   aparelho errado abria uma conversa vazia e cancelava a resposta — bug que deixava candidatos sem resposta.
8. Ordem de cada volta: responde vencidos → detecta → responde vencidos. Não lidas primeiro.
9. `_adotar`: conversa não lida de número fora dos vigiados → abre, `convite_anterior()`; se tem convite nosso recente,
   marca ENVIADO (com a data do convite) e agenda a resposta. Só para STATUS vazio/NOVO/ERRO ou número fora da planilha.
10. Prioridade: `motor.respostas_pendentes(aparelho)` (via `_ATEND`). O `Envio` espera (até 10 min) antes de cada convite
    enquanto houver resposta vencendo em até 30 s naquele aparelho.

11. Conferência (`conferir_conversa`): abre a conversa pelo número e vê se há mensagens do candidato depois da nossa
    última e não respondidas (`ultima_recebida`). Se sim, agenda resposta em 20–60 s. `varredura_completa` ao ligar o bot
    e quando a tela pede (`pedir_varredura`); depois rotação: 1 conversa por aparelho a cada `ROTACAO_SEG` (20 s), cada uma
    no máximo a cada `RECONFERIR_SEG` (30 min) — campo `conferido_em_<aparelho>` na memória. `esperando()` alimenta a tela.
12. `painel_log.PainelLog`: log com cores/filtros/busca; `classificar()` decide o tipo pelo emoji/palavras da linha.
    Não existe mais print de tela ao desconectar; `sistema.apagar_prints_antigos()` limpa `relatorios/desconectado_*.png`.

13. Caixa de respostas: a memória guarda por telefone `msg_texto`, `msg_em`, `msg_estado`
    (esperando | respondido | falhou_tentando | voce | manual | ok_sem_resposta) e `msg_obs`. `motor.caixa_de_respostas()`
    junta isso com ATENDER da planilha. Ações manuais: `responder_manual`, `dispensar`, `abrir_no_chrome` (usam a memória
    do bot ligado via `memoria_atual()` para não brigar com ele). Falha ao responder: `TENTATIVAS_RESPOSTA`=5 com espera 1–4 min.
14. `abrir_e_ler` confere o número no topo depois de clicar no item da lista (o WhatsApp reaproveita itens: o clique podia
    abrir OUTRA conversa) e, se não bate, abre pelo número.
15. CONFIRMADO e ATENDIDO estão em `bot.SILENCIO`: o bot não responde mais (CONFIRMADO segue lido para a Caixa).
    `bot._opcao()` acha 1–4 em mensagens curtas ("opção 3", "*3*", "três").
16. `aba_controle.AbaControle`: tabela editável da planilha, lançar números à mão, exportar.
18. `gemini_ia.py`: REST `generateContent` (urllib, cabeçalho `x-goog-api-key`, JSON com `responseSchema`
    {acao, resposta}). Modelo `cfg["gemini_modelo"]` (padrão `gemini-flash-latest`; 404 tenta 2.5-flash e 2.5-flash-lite).
    `Atendimento._reforco_ia()` só chama quando `bot.decidir` não entendeu (contar_falha ou ATENDER "Bot não entendeu").
    confirmar/outra_data viram `bot.decidir("1"/"2")`; sem_interesse usa o texto do bot; pessoa → ATENDER.
19. Imagens: `WhatsApp._enviar_imagem()` cola o arquivo (ClipboardEvent com File) na caixa; plano B: clipe +
    `input[type=file][accept*=image]`. Prévia = botão Enviar fora do `footer` (`JS_BOTAO_PREVIA`).
    `enviar(..., imagem=)` manda a imagem antes do texto (falha só loga; `_imagens_ok` evita repetir na nova tentativa).
    `cfg["imagem_convite"]` = cópia em `textos/imagem_convite.*`. Seletores NÃO testados no WhatsApp real ainda.
20. Conferência extra: fim do `Envio.run()` (`horas=12`) e `Atendimento.conferir_envios()` a cada 20 min
    (`maximo=8`, `voltar_erros=False`).
21. Repetidos: `Envio._repetido_agora()` antes de cada `wa.enviar` (outra linha com STATUS fora de ""/NOVO/ERRO/
    REPETIDO/SEM_WHATSAPP com o mesmo número normalizado, ou relatório de envios) → STATUS `REPETIDO` (em NAO_ENVIAR).
    `motor.outra_linha_com_convite()` usado na aba Controle. Migração de config `_convite_vivo_1099`.
27. `caixa_entrada.py`: `CaixaEntrada` no topo da aba Controle; `pendentes()` = `caixa_de_respostas` filtrado por PRECISA_VOCE+esperando; envio por `responder_manual`; `bot_responde_todos()` agenda `responder_em=agora`.
26. `piloto_ativo` e `bandeja` padrão False (migração `_sem_auto_v1`). `Atendimento` refaz `varredura_completa` a cada `VARRER_A_CADA` (30 min) sem pendentes.
25. Gemini lê TODA resposta escrita (`_reforco_ia`): só "1/2/3" puro fica com a regra fixa; silêncio escolhido pelo bot não vira resposta da IA.
24. Modo manual: `motor.MANUAL` (threading.Event). Checado em `Atendimento.run` (ao sair liga `_varrer`),
    `_uma_volta`, `_responder_um`, `varredura_completa`, `_verificar_anteriores`, `Envio.run` (`_esperar_manual`,
    antes da prioridade) e `Piloto.uma_volta`. UI: `App._alternar_manual` / `_lembrar_manual` (main.py).
22. `lembrete.py`: `Lembretes.rodar(enviar)` chamado no `_uma_volta` (aparelho 1, a cada 120 s, sem pendentes,
    máx. 3) com `Atendimento._enviar_lembrete`; estado em `candidatos/lembretes.json`; cfg `lembrete_*`.
    `fotos.py`: galeria em `textos/fotos/fotos.json`, `fotos_para(chave)` (máx. 2); usado no convite
    (`imagem_do_convite` → lista), confirmação/endereço (`_fotos_da_resposta`), lembretes e feriado.
    `whatsapp_web._lista()` aceita str ou lista em `enviar`/`responder_aberta`.
23. Planilha nunca apaga linha (`remover` marca REMOVIDO/REPETIDO): o `_linha` guardado pelo envio e pelo bot
    continua certo. `NAO_CONTA_COMO_CONVITE` é o conjunto único de status ignorados nas checagens de repetido.
    `_repetido_agora` também confere a PRÓPRIA linha. `_soltar_orfaos` limpa `responder_em` de quem saiu da vigia.
    `verificar_anteriores` tem lock. Gemini recebe a conversa sem telefones. Backup sem `gemini_chave`/`site_senha`.
17. Feriado: `cfg["feriados"]` (dd/mm/aaaa) é pulado por `entrevista.proximas()` e `seguinte()`.
    `motor.remarcar_feriado()` grava o feriado, passa ENVIADO/CONFIRMADO/REAGENDAR da data para a nova como ENVIADO
    e ATENDER/ATENDIDO só na data; `AbaControle._rodar_feriado()` manda `motor.texto_feriado()` (chave
    `aviso_feriado`, marcador extra `{data_antiga}`) via `responder_manual`. Falha no aviso → ATENDER.

## Como o envio funciona
`https://web.whatsapp.com/send?phone=<55...>` (recarrega a página) → cola o texto com um ClipboardEvent de paste (aceita
emoji e várias linhas) → Enter → espera a mensagem nova aparecer e sair do reloginho. Reveza os aparelhos conectados.
Respeita o limite diário de cada aparelho (contado pela planilha), o horário de envio, o intervalo sorteado e as pausas longas.
Com `espalhar_no_dia` (padrão True) o intervalo vira `motor.intervalo_espalhado()`: resto do horário ÷ convites que faltam
(±30%, mínimo `intervalo_min`, máximo 45 min). `velocidade.resumo_24h()` mostra a conta na tela.
**Fila dividida (nunca 2 aparelhos para a mesma pessoa):** no início de `Envio.run` tira `planilha.repetidos_na_fila()`
(com `remover`), deduplica por telefone normalizado e reserva cada linha para UM aparelho (round-robin entre os com cota;
APARELHO já preenchido é respeitado) gravando tudo com `planilha.atualizar_varios()`. Cada aparelho tem a sua lista
(`filas[nome]`). Erro → volta para o fim da lista DO MESMO aparelho (2 tentativas, depois ERRO). Outro aparelho só pega
linha reservada nesta rodada (`reservas`), nunca tentada (`tentados`), e cujo dono está sem cota ou desconectado.
`WhatsApp.convite_anterior()` ignora mensagens com erro, mas reloginho conta como enviado.
`sistema.internet_ok()` também funciona atrás de proxy (HEAD via urllib) e aceita prova recente (mensagem que saiu).

## Se o WhatsApp Web mudar e quebrar
Os seletores ficam no topo de `whatsapp_web.py`: `SEL`, `JS_MENSAGENS` e `JS_LISTA`. Para descobrir a estrutura nova,
rode um script que abre o WhatsApp com `WhatsApp("Aparelho 1").abrir()` e imprime `driver.execute_script(...)` com os
atributos das linhas `#main div[role="row"]` e dos itens `#pane-side div[role="listitem"]`.
Feche o programa antes: o mesmo perfil do Chrome não abre em dois lugares ao mesmo tempo.

## Bot rápido (dez/2026)
`JS_LISTA` devolve `nossa` (item da lista com ícone de tique/reloginho = última mensagem é nossa). `_detectar`: vigiado
com `nossa` e lido → só marca `conferido_em_<ap>`; vigiado sem `nossa` → abre uma vez por assinatura (`checado_<ap>`),
mesmo lido no celular. Não vigiado sem `nossa` ou não lido → `_adotar` (precisa convite nosso na conversa).
`varredura_completa` lê a lista antes (40 telas) e chama `_detectar` a cada 2 conferências; cada conversa uma vez por
varredura (`pular`). Conferência contínua só sem respostas pendentes e abre pela lista (`abrir_e_ler`).
`config.carregar` migra 180/300 s para 20/40 uma vez (`_bot_rapido`).
`textos.com_indicacao()` põe a resposta `indique_amigo` no convite (antes do menu) e na confirmação.

## Rascunhos e contato com nome
`WhatsApp._colado` guarda o texto colado; `_nao_deixar_rascunho()` (antes de `driver.get` e de clicar outra conversa)
apaga se a caixa ainda tem esse texto. `_aberta_por` = número aberto pelo link: `responder_aberta` aceita topo sem
número (contato com nome) se `_aberta_por` bate. `JS_LISTA.rascunho` (prévia "Rascunho:"/"Draft:").
`Atendimento.resolver_rascunhos()` a cada 3 min; `_aprender_titulo`/`_nomes_vistos` mapeiam nome do contato → telefone
(nome em 2 números é ignorado). `devolver_falhas_ao_bot()` roda uma vez (`_devolveu_falhas_v2`).

## Indicações e outra data
`JS_MENSAGENS` marca `contato` (cartão vCard: botão Conversar/Mensagem ou ícone vcard) e `contato_txt`.
`Atendimento._indicados()` acha celulares no texto (`telefone.achar_telefones`) e nos cartões; cartão sem número →
`WhatsApp.numero_do_contato(chave, tel)` (clica Conversar, lê o topo, Esc, volta). `_registrar_indicados` →
`planilha.adicionar(origem="Indicação", obs="Indicado por ...")`. Texto sem os números (`_sem_telefones`) vai para
`bot.decidir`; só número → agradece (`indicacao_recebida`), não conta falha. Cartão ilegível → ATENDER.
Outra data: `bot.MAX_REAGENDAR = 3`; `cfg["_reagendou"]` vem de `memoria["reagendou"]`. `textos.RESPOSTAS_ANTIGAS`
troca textos de fábrica antigos salvos em respostas.json.

## Nuvem (dashboard do RH)
`sync_nuvem.Sincronizador(app)`: liga em `App._ligar_nuvem()` se `nuvem_ativo` + `nuvem_url` + `nuvem_chave` +
`nuvem_senha`. `uma_vez()` nunca levanta exceção (só muda `situacao` e loga uma vez por erro). Sobe só o que mudou
(assinatura sha1 por candidato em `candidatos/nuvem.json`); sem mudança manda pacote vazio (o dashboard vê
`ultima_sync` e sabe que o PC está ligado). id do candidato = HMAC-SHA256(telefone normalizado, `nuvem_segredo`)[:32];
`nuvem_segredo` é gerado uma vez e vai no backup (senão os ids mudam); `nuvem_senha` e `nuvem_chave` NÃO vão.
Fila/REMOVIDO/REPETIDO não sobem. Presença: app e dashboard marcam; vence o `marcado_em` mais novo
(`Presencas.aplicar_remotas`). Esquema SQL e dashboard React ficam em `fy-entrevista-rh/` (fora deste zip).
Testes: `tests/test_nuvem.py`.

## Site de acompanhamento
`painel_web.SitePainel(fonte, porta, senha)`: http.server em 0.0.0.0:`site_porta` (8787), Basic auth usuário `fy`,
senha `site_senha` (6 dígitos gerada). `/` = página, `/estado.json` = `App._estado_site()` (planilha em cache 10 s,
log de `App.log_recente` passado por `mascarar`). Só leitura. Nada vai para a internet.

## Abas roláveis
`tema.aba_rolavel(abas, texto)` cria a aba dentro de um Canvas com barra; `tema._rodinha` (bind_all) rola a aba sob o mouse, exceto em Text/Treeview/Listbox com conteúdo a rolar. Configurações tem a rolagem própria.

## Uma cópia só / iniciar com o Windows
`main.ja_esta_aberto()` trava a porta 127.0.0.1:47613. A segunda cópia manda `MOSTRAR` para essa porta e sai;
`ouvir_pedido_de_mostrar()` na primeira chama `_mostrar_janela()` (deiconify + topmost por 400 ms). Com `--minimizado`
(registro Run) a janela começa minimizada e só é escondida (withdraw) depois que o ícone da bandeja existe.

## Regras ao mudar o código
- Rode os testes: `.venv\Scripts\python -m unittest discover -s tests`.
- Mudou um texto padrão? Os arquivos em `textos/` têm prioridade. Apague a pasta para recriar com o padrão (isso perde as edições).
- Nunca leia nem envie `perfil_whatsapp/` (é o login do WhatsApp) nem a planilha com dados pessoais de candidatos.
- Gere o .exe com `GERAR_PROGRAMA.bat`.

## Novidades (robustez)
| Onde | O quê |
|---|---|
| `velocidade.py` | Níveis prontos (`NIVEIS_ENVIO`, `NIVEIS_BOT`), `estimar_segundos()`, `por_hora()`. Função pura, com testes |
| `motor.Envio` | Controles `pausar()`, `continuar()`, `pular_espera()`, `parar.set()`; `estado`/`proximo_em` para a tela. Toda falha de um número vira "tenta no fim da fila" e depois ERRO; aparelho com 3 erros descansa 5 min; sem aparelho espera 10 min; `_gravar()` tenta várias vezes (Excel aberto) e nunca derruba o envio |
| Duplicado | Relatório `relatorios/envios_*.csv` (último resultado por telefone). Linha sem `ENVIADO_EM` que o relatório diz "enviado" não recebe de novo; com `ENVIADO_EM` e STATUS apagado = reenvio de propósito |
| `motor.verificar_anteriores()` | Antes de cada envio (config `verificar_antes`) e pelo botão: confere no WhatsApp (`WhatsApp.verificar_envio`) os ENVIADO das últimas 48 h; o que não está na conversa volta para a fila e grava `nao_confirmado` no relatório; ERRO volta uma vez. Já conferidos em `candidatos/verificados.json` |
| `motor.Atendimento` | Cada candidato isolado (`_detectar_um`, `_responder_um`); 3 falhas → ATENDER; nunca desliga sozinho; `conversas_todas()` rola a lista a cada 60 s |
| `JS_MENSAGENS` | Direção pelo remetente de `data-pre-plain-text` da própria mensagem (fora de citação); texto ignora trecho citado |
| `main.App.log` | Também grava em `relatorios/log_AAAA-MM-DD.txt`; "→ ATENDER" apita |

## App no PC (automação)
| Onde | O quê |
|---|---|
| `sistema.py` | `internet_ok()`, `notificar()` (toast do Windows via PowerShell), `iniciar_com_windows()` (HKCU\...\Run com `--minimizado`), `fazer_backup()`/`restaurar_backup()` (sem `perfil_whatsapp`) |
| `gemini_ia.py` | IA Gemini opcional: `sugerir()` devolve {acao, resposta} ou None; `testar()` para o botão |
| `piloto.py` | `Piloto` (thread, a cada 60 s): internet, `WhatsApp.estado()` de cada aparelho (conectado/qr/banido/fechado), grava quedas em `candidatos/piloto.json`, reabre Chrome, recarrega QR a cada 5 min, liga bot, começa envio (`app.iniciar_envio_auto`) se fila+horário+aparelho com limite e não `envio_parado_a_mao`, avisa fila vazia/baixa (repete a cada 3 h) |
| `whatsapp_web.py` | `estado()` não bloqueia (lock com timeout → 'ocupado'); `_lancar()` mata Chrome órfão do mesmo perfil; `recarregar()` |
| `main.py` | Bandeja (pystray), faixa de avisos, `--minimizado`, instância única (porta 127.0.0.1:47613), aba Configurações com rolagem e bloco Automação |
| `instalar.ps1` / `INSTALAR.bat` | Instala em `%LOCALAPPDATA%\FY Entrevista`, atalhos, início com Windows; reinstalar = atualizar mantendo dados. `-SoCopiar -Destino X` para testar |

28. **Rascunho ao sair da conversa:** `_nao_deixar_rascunho` (whatsapp_web.py) apaga texto nosso que não saiu, mesmo que seja só um pedaço. Se ainda sobrar texto, o número vai para `wa.rascunhos_deixados` e o motor resolve na hora (`_resolver_um_rascunho`), sem esperar a varredura de 3 min.
29. **Convite preso em rascunho:** o Enviar procura o botão pelo aria-label "Enviar/Send" (exato ou contido, sem áudio) ou pelo ícone `data-icon*=send`; se não achar, Enter na caixa. A caixa é lida por innerText. Em qualquer falha a caixa é apagada à força (`_limpar_caixa(forcar=True)`), e antes de trocar de conversa também.
