# Primeiros passos

Este roteiro leva da instalação até a primeira conversa. Se o NexusAI já estiver instalado, pule para “Abrir e configurar”.

## Instalar

Siga [Instalação e configuração](../INSTALACAO.md). A instalação a partir do código-fonte precisa de Python 3.11+, Node.js LTS e Git. Engines e modelos são componentes separados e podem exigir downloads adicionais.

## Abrir e configurar

1. Inicie o NexusAI pelo script `scripts\Iniciar-Assistente.bat`.
2. Abra `http://127.0.0.1:8000` no mesmo computador.
3. Vá a **Configurações → Modelos** e escolha um provedor e um modelo de conversa.
4. Envie uma mensagem curta para confirmar que o modelo está respondendo.

Um provedor local, como um servidor `llama.cpp`, precisa estar rodando no endpoint configurado. Para um provedor em nuvem, configure a chave na tela local de provedores. O NexusAI não precisa de uma conta de usuário para abrir a interface local.

## Escolher recursos

- **Provedores** conectam o NexusAI a um modelo de chat local ou em nuvem.
- **Engines** executam tarefas de mídia. Modelos e engines ausentes precisam ser instalados no Model Hub.
- **Skills** ajudam o agente a seguir procedimentos especializados; a escolha é automática.
- **Plugins** adicionam ferramentas ao agente e são ativados em sua própria área de Configurações.

Veja os guias de [modelos e visão](01-chat-modelos-visao.md), [engines e mídia](02-engines-e-midia.md), [Skills e ferramentas](03-ferramentas-e-skills.md) e [Plugins](04-plugins.md).

## Usar a CLI

O terminal usa o mesmo backend e as mesmas configurações do site. Consulte [CLI para usuários](05-cli.md) para iniciar uma conversa e executar comandos sem abrir o navegador.

## Se algo não funcionar

Confira [Solução de problemas](07-solucao-de-problemas.md). Para entender onde o NexusAI guarda o banco, os logs e os arquivos criados, leia [Dados, arquivos e permissões](06-dados-arquivos-e-permissoes.md).
