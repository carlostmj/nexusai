# Central de documentação do NexusAI

Esta pasta reúne guias para usar o NexusAI, entender suas partes e desenvolver extensões. Comece pela trilha de usuário; consulte a área de desenvolvimento para detalhes internos e contribuição.

## Começar a usar

1. [Primeiros passos](usuario/00-primeiros-passos.md): instalação, inicialização e primeira conversa.
2. [Chat, modelos e visão](usuario/01-chat-modelos-visao.md): provedores, seleção de modelos, raciocínio e envio de imagens.
3. [Engines e mídia](usuario/02-engines-e-midia.md): imagens, voz, transcrição, vídeo e 3D.
4. [Gerenciamento de modelos locais](usuario/09-gerenciamento-modelos-locais.md): catálogo dinâmico, fila, troca e tempo de permanência na memória.

## Guias de uso

- [Ferramentas e Skills](usuario/03-ferramentas-e-skills.md): como o agente decide quais recursos usar.
- [Plugins](usuario/04-plugins.md): extensões do sistema e de desenvolvedores pela interface.
- [CLI](usuario/05-cli.md): uso do agente pelo terminal, sem abrir o site.
- [Dados, arquivos e permissões](usuario/06-dados-arquivos-e-permissoes.md): workspace, artefatos, privacidade e acesso ao sistema.
- [Solução de problemas](usuario/07-solucao-de-problemas.md): verificações práticas para problemas comuns.
- [Glossário](usuario/08-glossario.md): termos usados nas telas e nos guias.

## Desenvolvimento

- [Guia para desenvolvedores](desenvolvedores/README.md): mapa do código, arquitetura, testes e extensões.
- [Arquitetura do ecossistema](NEXUSAI_ECOSYSTEM_ARCHITECTURE.md): componentes, fluxo de uma mensagem e persistência.
- [Criar Plugins](PLUGINS.md): manifesto, registro de ferramentas, CLI e ciclo de vida.
- [Checklist de implementação](IMPLEMENTATION_CHECKLIST.md): funcionalidades e pendências conhecidas.

## Referência existente

- [Instalação detalhada](INSTALACAO.md)
- [CLI completa](CLI.md)
- [Dados e credenciais](DADOS_E_CREDENCIAIS.md)

Os guias descrevem o comportamento atual do projeto. Recursos que dependem de modelo, engine ou configuração local são identificados como tais; um recurso listado aqui não significa que os pesos ou executáveis já estejam instalados no computador.
