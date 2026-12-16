# Ferramentas e Skills

Ferramentas executam ações: pesquisar na web, ler ou editar arquivos, rodar comandos ou criar mídia. Skills fornecem instruções especializadas que ajudam o agente a escolher e usar essas ferramentas.

## Escolha automática de Skills

O agente seleciona Skills de acordo com o pedido e pode pesquisar o catálogo quando precisa de uma orientação especializada. Você não precisa escolher uma Skill antes de conversar. Uma Skill não instala uma engine nem executa código sozinha; ela orienta o agente e declara as ferramentas necessárias.

## Ferramentas

As ferramentas disponíveis dependem do sistema operacional, das engines, do provedor e das opções habilitadas em **Configurações → Ferramentas**. O agente pode selecionar ferramentas conforme a tarefa. Se uma ferramenta estiver desligada ou faltar uma dependência, a tarefa pode parar com uma mensagem de erro.

Operações locais podem ler e alterar arquivos, executar comandos e interagir com o Windows. Revise o objetivo e os caminhos envolvidos antes de pedir instalações, exclusões ou mudanças de configuração. A CLI oferece `--read-only` para bloquear operações que alteram arquivos ou o sistema.

## Quando pedir pesquisa

Peça pesquisa na web quando a informação for atual, desconhecida ou precisar de fontes. O agente também pode abrir URLs enviadas na conversa quando a ferramenta web estiver disponível. A pesquisa depende da conexão e dos serviços de busca configurados.

## Plugins e Skills

Plugins registram novas ferramentas e aparecem em **Configurações → Plugins**. Skills permanecem instruções selecionáveis automaticamente. Para criar Plugins, consulte [Criar Plugins](../PLUGINS.md); para localização e formato das Skills, veja [a arquitetura](../NEXUSAI_ECOSYSTEM_ARCHITECTURE.md#skills-e-ferramentas).
