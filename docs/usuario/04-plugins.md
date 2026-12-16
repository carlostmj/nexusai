# Plugins

Plugins estendem o agente com ferramentas. Eles têm uma área própria em **Configurações → Plugins**, separada das Engines, que executam modelos e tarefas de mídia.

## De onde vêm

- Plugins de **NexusAI** são distribuídos com o projeto.
- Plugins de **Desenvolvedor** ficam em `Documents/Nexus/plugins/` e são encontrados quando o NexusAI inicia.

A distribuição atual inclui **Diagnóstico do sistema**, que informa a versão do Python, o sistema operacional e a arquitetura local.

Ela também inclui o **NexusTube**, que baixa um link do YouTube como vídeo MP4 ou áudio MP3. Os arquivos ficam em `Documentos/Nexus/videos` e `Documentos/Nexus/music` e aparecem na Galeria. O FFmpeg local é necessário para combinar faixas de vídeo e converter áudio. Use somente conteúdo que você tem autorização para baixar.

Plugins novos de desenvolvedor ficam desligados até serem ativados. Depois de adicionar ou remover uma pasta, abra novamente **Configurações → Plugins** para atualizar a lista; não é preciso reiniciar o NexusAI.

## Ativar e desativar

Abra **Configurações → Plugins**, confira nome, origem, descrição e ferramentas, e use o controle ao lado do plugin. As ferramentas registradas pelo plugin aparecem em **Configurações → Ferramentas** e podem ser usadas pelo agente e pela CLI.

## Confiabilidade

Um plugin é código Python executado dentro do processo do NexusAI, com as permissões do usuário do Windows; ele não roda em sandbox. Ative somente plugins escritos por você ou cujo código você revisou. Desativar um plugin impede novas chamadas às ferramentas dele, mas não encerra tarefas de fundo que o plugin iniciou; nesse caso, reinicie o aplicativo.

Para criar ou revisar uma extensão, consulte o [guia de desenvolvimento de Plugins](../PLUGINS.md).
