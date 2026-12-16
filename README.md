# ORG LUNAR • Bot de filas Free Fire

Bot Discord em Python com:
- Painel privado `/config` com **Auto Servidor**, **Auto Fila + Logs** e **Escolher filas**.
- Estrutura de canais com emojis, sem criar cargos.
- Canais internos com permissões privadas; detecta cargos existentes de dono/admin/aux/mediador/analista.
- Filas Mobile, Emulador, Misto e 1 de Vida; formatos 1x1, 2x2, 3x3 e 4x4.
- Seleção de preço e estilo **Normal / Gelo normal / Infinito**.
- Tópicos privados para partidas encontradas.
- Tickets privados, logs separados (bot, Pix, ticket e fila), ranking e perfil.
- Gerador de keys `/dono` com validade e limite de ativações, ativação, expiração e revogação.
- Banco SQLite persistente.

## Instalação
1. Use Python 3.11 ou superior.
2. Instale as dependências: `pip install -r requirements.txt`.
3. Copie `.env.example` para `.env`.
4. Preencha `DISCORD_TOKEN` e `OWNER_ID`.
5. No Discord Developer Portal, habilite **Server Members Intent**. Convide o bot com `bot` e `applications.commands` e permissões para gerenciar canais, criar tópicos privados, enviar mensagens, incorporar links e gerenciar threads.
6. Execute: `python bot.py`.

## Comandos principais
`/config`, `/dono`, `/ativarkey`, `/revogarkey`, `/filas`, `/ticketpainel`, `/aux`, `/ranking`, `/rankingmediador`, `/mediador`, `/setpix`, `/pix`, `/setlog`, `/setstaff`, `/perfil`, `/fila`, `/limparfila`, `/ajuda`.

## Atenção antes de usar Auto Servidor
O botão **Auto Servidor** apaga todas as categorias e canais existentes do servidor e depois cria a estrutura padrão. É irreversível. Faça backup e teste em um servidor vazio primeiro. O bot não apaga cargos, membros ou integrações. Canais de equipe ficam ocultos para `@everyone`; o dono do servidor sempre recebe acesso. Se não houver cargo de equipe reconhecido, adicione um cargo existente e configure com `/setstaff`.

## Limitações e notas operacionais
- A fila agrupa jogadores até completar o formato (1x1 = 2 jogadores; 2x2 = 4; 3x3 = 6; 4x4 = 8). Para 3x3/4x4, o tópico privado inclui todos os participantes.
- O botão de encerrar remove o tópico da partida quando um participante clica.
- O comando `/aux` registra vitória; a confirmação de resultado é manual pela equipe.
- As keys são limitadas por servidor, expiram no banco de dados e podem ser revogadas. A ativação da key está implementada como controle de licença; o bot não vende nem processa pagamentos.
- Os logs só são enviados depois que os canais forem vinculados em `/config` ou `/setlog`.
- O bot usa avatar e nome atuais do Discord do jogador nos dados da partida.
- Para produção, mantenha o token apenas no `.env`/Secrets do provedor e nunca publique esse arquivo no GitHub.
