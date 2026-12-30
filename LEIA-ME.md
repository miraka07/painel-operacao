# Painel da operação

Abre pelo ícone **Painel da Operacao** da área de trabalho, em janela própria (Edge com perfil separado, fora do Chrome). Link de fora abre no Chrome. O painel também liga sozinho com o Windows. Sem o ícone: **Abrir painel.bat**. Endereço: http://127.0.0.1:8765 (só funciona neste computador).

## O que cada tela faz

- **Agora:** os vídeos que esperam você, separados em Histórias de IA, Vídeos 3D e Memes e curiosidades. Depois, quem está com o Chrome, próximos dias e estoque de cada canal.
- **Aprovar:** escolhe o tipo de vídeo, assiste e decide. A aprova, J pede ajuste, R reprova. O motivo vai para a nota `01-Dashboard\Decisoes-do-Painel.md` do cofre. Embaixo ficam os que você já decidiu (Pediu ajuste, Reprovados, Aprovados), com a versão: clique para assistir de novo, ver o que você escreveu e mudar a decisão. A busca (tecla /) acha por código, título ou canal; as setas para cima e para baixo trocam de vídeo, para os lados andam 3 segundos e V acelera. Cada vídeo já decidido mostra onde está: no ar, programado com dia e hora, ou sem programar. Vídeo novo entra sozinho em até 20 segundos, com aviso na tela e o número na aba do navegador.
- **Publicar:** libera a postagem. Só sai o vídeo que você aprovou **e** liberou. Cada página tem a sua aba. **Montar os N** prepara de uma vez todos os aprovados, com a legenda e o horário da agenda; **Liberar várias** mostra a lista inteira para você conferir e desmarcar antes de confirmar. Vídeo que outra sessão já programou é recusado, com o motivo.
- **Postados:** quadro por página (vídeos, no ar, programados, sem programar e até que dia há vídeo marcado), o que foi ao ar em cada página do Facebook, o que já foi comentado e o que falta. Lê a agenda e a fila de comentários das sessões. Só escreve na agenda quando o próprio painel programa ou posta, para ninguém repetir o vídeo. Mostra as views de 24 h e 48 h, quando a página está ligada. Vídeo sem link registrado nunca aparece como postado: depois do horário ele vai para "Conferir".
- **Ao vivo:** todos os canais, páginas e perfis em colunas, como no Trello. Cada coluna mostra foto, inscritos, views das últimas 24 h (por hora), o que está programado e o que foi ao ar, com as views de cada vídeo. **Vídeos** é a lista única de tudo que foi postado, do mais novo para o mais antigo, com o canal que postou. **Comparar** põe todos lado a lado, em 7 ou 30 dias. **Ver tudo** abre um canal inteiro. **Abrir conta** abre o Studio ou a página em uma janela só daquela conta, fora do Chrome.
- **Trello:** seus quadros com o fundo, as listas, os cartões e as etiquetas do Trello. Clique no cartão para ver descrição, checklist, anexos e comentários. Busca, filtro por etiqueta e arrasto para os lados. A tela só lê. A única coisa que o painel cria no Trello é um cartão, quando você clica em Trello no Garimpo, e só se o token tiver permissão de escrita. O token só de leitura continua servindo para ver os quadros. O mesmo vídeo não ganha dois cartões.
- **Garimpo:** você navega de verdade no YouTube e no Facebook, dentro do painel, e guarda o que achou com nota, etiquetas e views. O mesmo vídeo nunca entra duas vezes. Apagar dá para desfazer. **O que buscar agora** aprende com o que você guarda (a partir de 5 vídeos de fora) e com os títulos que passam do normal em cada canal nosso. Clique em YouTube ou Facebook para abrir a busca ali mesmo. Canal que mudou de assunto só conta a partir da data `aprende_desde`, no `config.json`.
- **Chats:** quais conversas esperam resposta sua.
- **Conexões:** várias contas do Facebook e do YouTube no mesmo lugar. Cada conta tem o botão Entrar, que abre o login no Chrome em que ela já está. No Facebook, um login liga todas as páginas do perfil. No YouTube, um login por canal. O passo a passo aparece um de cada vez. Se uma página pedir login de novo, só ela para; as outras continuam. Também liga o Trello. As contas e os canais de cada uma ficam em `contas`, no `config.json`. No Google, basta baixar o JSON da chave: a tela mostra o botão **Usar esta chave**, que guarda no Windows e apaga o arquivo da pasta Downloads (`downloads` no `config.json`).

## Sino

- **Postado:** vídeo novo no ar, visto pela leitura do canal ou pela fila.
- **Viral:** o vídeo passou uma marca de views. As marcas ficam em `marcas_views`, no `config.json`. Se passar duas de uma vez, avisa só a maior. Vídeo sem medida não conta.
- **Erro:** postagem que não saiu ou ficou em dúvida, e canal que precisa entrar de novo.

Cada coisa avisa uma vez só. Na primeira vez que o painel lê um canal, o que já existia entra como visto. Canal que só aparece nas notas, sem leitura, não avisa. **Replicar esqueleto** guarda o vídeo no Garimpo, marcado como nosso.

## Avisos no WhatsApp

Os avisos do sino chegam no seu WhatsApp. Precisa do Node 24 e, uma vez só, de `npm ci --ignore-scripts` dentro da pasta `whats`.

1. Em **Conexões**, clique em **Ligar WhatsApp**.
2. No celular: Aparelhos conectados, Conectar aparelho, e aponte para o código da tela.
3. Escolha o que avisar e clique em **Mandar um teste**.

Este caminho não é o oficial do WhatsApp, e o número pode ser bloqueado. Por isso o painel manda pouco: no máximo uma mensagem por minuto, juntando os avisos, e só para o seu número. Ele não guarda nem mostra as mensagens que você recebe. O login fica cifrado em `dados\whats`. **Desligar** desfaz a ligação.

Mensagem para o próprio número costuma chegar sem tocar. Para tocar, ligue com um segundo número seu e escreva o principal em "Mandar para outro número seu".

## Cópia para o GitHub

`python copia.py` monta a pasta `para-github`, só com o programa. Ficam de fora dados, logins, contas, `config.json` e os testes. Se achar email, id de canal ou pasta deste computador, ele avisa para não enviar. O passo a passo de quem recebe está em `INSTALAR.md`.

## Garimpo: a janela e a extensão

YouTube e Facebook não deixam aparecer dentro de outra página. Por isso o painel encaixa na tela uma janela do Edge, com pasta própria (`garimpo`), separada das contas da operação. Vídeo, som, login e curtidas são os do próprio site. O painel e a extensão não curtem, não comentam e não rolam nada.

A extensão conta ao painel qual vídeo está aberto e põe uma barrinha no site: Copiar link, Salvar, Anotar e Trello (Alt+C, Alt+S, Alt+A, Alt+T, quando você não está digitando). Instala uma vez só:

1. Na tela Garimpo, clique no botão que abre a pasta da extensão. Abre também uma janela do garimpo.
2. Nessa janela, digite `edge://extensions` e ligue o **Modo de desenvolvedor**.
3. Clique em **Carregar sem pacote** e escolha a pasta `extensao`.

A nota nunca é trocada às cegas: se um agente, a barrinha ou outra tela somou algo enquanto você escrevia, a linha nova fica embaixo da sua. Se o painel reiniciar no meio da nota, aperte F5: ela volta e é guardada.

Se o painel for fechado à força com o vídeo à vista, a janela do vídeo fica por cima até o painel ligar de novo; aí ela sai da frente em uns 6 segundos.

Instale só nessa janela, não no seu navegador do dia a dia. Se mudar a pasta do painel de lugar, carregue de novo. A extensão fala só com o painel, neste computador, na porta 8765, e só consegue avisar o vídeo, salvar e anotar.

As views vêm da página pública, pelo `yt-dlp`, sem login. Quando não dá para ler, aparece "não medido", que não é zero. O YouTube às vezes bloqueia essa leitura e pede login; o painel não contorna o bloqueio, e o vídeo fica "não medido".

## Janelas por conta

Cada conta (Google ou Facebook) tem a sua janela do Edge, com pasta própria. Um login não se mistura com o outro. Você entra uma vez em cada janela e ela lembra. A senha é digitada por você, na página do Google ou do Facebook; o painel não vê nem guarda.

O painel não esconde nem disfarça o computador. Nenhum programa garante que um canal não cai. O que ajuda: postar pela API oficial, uma janela por conta e conteúdo dentro das regras.

## De quanto em quanto tempo os números mudam

- **YouTube ligado:** views de 2 em 2 minutos. **Sem ligar:** pela página pública, que atrasa e não mostra os agendados.
- **Facebook ligado:** cada página a cada 10 minutos, para não passar do limite da Meta. **Sem ligar:** aparece o que está na agenda, sem views.
- Barra listrada é hora sem leitura, não é zero. Barra clara é estimativa entre duas leituras.

## Regras que o painel não deixa quebrar

1. Nada é publicado sem aprovação do vídeo e liberação da postagem, as duas feitas por você.
2. Se o arquivo do vídeo mudar depois do seu ok, o ok cai. Se mudar enquanto você assiste, o painel avisa e pede para assistir de novo.
3. O mesmo vídeo não entra duas vezes na fila nem sai duas vezes no mesmo canal.
4. Se a internet cair no meio do envio, o painel não repete sozinho. Ele pergunta se saiu.
5. Antes de cada envio, confere se a chave é do canal certo.
6. A capa é copiada quando a postagem é montada. Para trocar a capa, cancele a postagem e monte de novo.

## Para os agentes (sem Chrome)

Rodar dentro desta pasta. A resposta vem em JSON.

```
python painel.py postar --canal pagina1 --video "D:\...\VIDEO-v5.mp4" --capa quadro:2 --descricao "legenda" --proximo --sessao "nome do chat"
python painel.py postar --canal canal1 --video X.mp4 --capa X.jpg --titulo "..." --descricao "..." --quando "2026-12-30 19:00"
python painel.py fila --canal pagina1
python painel.py decisoes --canal pagina1
python painel.py metricas --canal canal1 --agora
python painel.py retencao --canal canal1 --video ID
python painel.py garimpo --etiqueta gancho --favoritos
python painel.py garimpo-salvar --url LINK --nota "o que prende" --etiquetas gancho,som
python painel.py conexoes
python painel.py avisos
```

`postar` só coloca na fila. O agente nunca aprova nem libera.

`avisos` mostra os últimos 60 do sino. Só lê: não marca nada como visto.

`garimpo` traz os vídeos de referência que o dono guardou, com a nota dele. Em `garimpo-salvar`, a nota nova entra embaixo da antiga, mesmo com dois agentes ao mesmo tempo ou com o item apagado (ele volta), e as etiquetas somam.

Várias sessões podem usar estes comandos ao mesmo tempo: não há vez nem trava. Com `--proximo`, cada vídeo ganha um horário só dele.

## O que entra na lista de vídeos

Só vídeo entregue. Prévia, prova e pedaço ficam de fora. O vídeo aparece sozinho quando o chat faz uma destas coisas:

- **Facebook:** escreve `PRONTO vN` na linha do código, na `FILA.md`. Reel de afiliado aparece na versão com setas, que é a que vai ao ar (dono, 26/12). O aprovado sem setas volta para aprovar com elas. O sem setas não entra na fila de postagem.
- **YouTube:** deixa ao lado do vídeo a ficha com título ou a capa, ou cita o arquivo na nota da tarefa, em uma linha que começa com "- Final:", "- Vídeo:" ou "- Arquivos:". Com `textos` na pasta, vale o título do arquivo de textos.
- Vídeo na agenda ou com decisão sua também entra.

## De onde vem o registro de postados

- YouTube: página pública do canal, sem chave. Post novo entra em até 15 minutos.
- Facebook, Instagram e TikTok: notas do cofre, juntadas uma vez em 25/12/2026 (`iniciais\postados.json`). O Facebook passa a se atualizar quando for conectado. Instagram e TikTok ficam parados nessa lista.

## O que o painel não consegue saber

- **"Não lida" na grade:** a agenda daquele canal não está nas notas e a API não está ligada. Confira no site antes de marcar horário.
- Canal com `agenda` ligada no `config.json`: os horários vêm das notas do cofre. Se um chat agendar e não anotar, o painel não vê.
- Vídeo sem decisão fica na lista até você decidir, a partir de 20/12/2026 (`pendentes_desde`, no `config.json`). O já postado sai da lista depois de 6 dias (`dias_youtube`) e continua no registro de postados.

## Limites oficiais (conferidos em 26/12/2026)

- **YouTube:** 100 envios por dia somando todos os canais do mesmo app. Com o app do Google em modo Teste, o login vence em 7 dias; em produção, não.
- **Facebook:** 30 reels por página em 24 h, de 3 a 90 segundos, agendamento de até 29 dias. O app da Meta precisa estar publicado (Ao vivo) para o público ver os reels.

## O que continua manual

- Fixar comentário no YouTube: a API não permite. No Facebook não é cobrado (dono, 26/12).
- "Visualizado x deslizado" dos Shorts: só no Studio.
- Cancelar ou remarcar o que já foi agendado no site: no Studio ou no Planner.
- Gerar vídeo no Flow: não existe API oficial.

## Precisa ficar ligado?

Para **enviar**, sim: o painel precisa estar aberto no momento em que você libera. Depois disso o vídeo fica agendado no próprio YouTube ou Facebook e sai mesmo com o PC desligado. O 1º comentário sai quando o painel estiver aberto depois da publicação.

## Onde ficam as coisas

- `config.json`: canais, perfis, grupos, pastas, meta por dia e horários.
- `dados\painel.db`: decisões, fila, métricas e postados. `dados\capas`: capas das postagens.
- `extensao`: a extensão do Edge usada no Garimpo. `dados\garimpo.json`: qual é a janela encaixada.
- Chaves: variáveis de ambiente do Windows que começam com `PAINEL_`. Nunca em arquivo.
- Testes: `python testes\teste_painel.py`. Não usam internet nem tocam no cofre.
