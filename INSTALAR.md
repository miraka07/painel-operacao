# Instalar o painel em outro computador

Cada pessoa tem o seu painel, com as suas contas. Nenhum login, chave, vídeo aprovado ou número vem junto neste projeto.

## O que precisa ter no Windows

- Python 3.12, com a opção "Add to PATH" marcada na instalação.
- Node 24, só para os avisos no WhatsApp.
- Microsoft Edge (já vem no Windows).
- ffmpeg, para tirar capa de um quadro do vídeo.

## Passo a passo

1. No PowerShell, baixe o projeto e entre na pasta: `git clone https://github.com/miraka07/painel-operacao`, depois `cd painel-operacao`. Precisa do Git instalado.
2. Instale as peças do Python: `python -m pip install -r requirements.txt`
3. Instale as peças do WhatsApp: `cd whats`, depois `npm ci --ignore-scripts`, depois `cd ..`
4. Abra com dois cliques em **Abrir painel.bat**. Na primeira vez o painel cria o seu `config.json`.
5. Feche o painel e abra o `config.json`. Troque os canais, as contas e as pastas de exemplo pelos seus. Depois abra de novo.
6. No painel, entre em **Conexões** e ligue as suas contas. Você cria o seu app do Google, o da Meta e a sua chave do Trello: a tela mostra o caminho.

## Cuidados

- O repositório é **público**. Nunca envie para ele conta, chave, vídeo ou número seu.
- Para receber uma versão nova: feche o painel e rode `git pull` na pasta. O seu `config.json` e a pasta `dados` ficam como estão.
- O `.gitignore` já deixa de fora `config.json`, a pasta `dados` e a lista de postados. Não force o envio deles.
- As chaves ficam nas variáveis do Windows de cada computador, nunca em arquivo.
- O painel só abre no próprio computador. Ele não é acessível pela internet.
