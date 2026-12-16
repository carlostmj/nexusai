# Dados, arquivos e permissões

O NexusAI é executado no computador do usuário. Isso não significa que todo conteúdo permaneça sempre local: mensagens e imagens podem ser enviadas ao provedor em nuvem selecionado; pesquisa e leitura de páginas acessam a internet quando usadas.

## Onde os dados ficam

| Tipo | Local padrão |
| --- | --- |
| Banco local, conversas e provedores | `backend/data/database/assistant.db` |
| Logs de execução | `backend/data/logs/` |
| Workspace e uploads | `Documents/Nexus/workspace/` |
| Arquivos gerados | `Documents/Nexus/artifacts/` |
| Plugins de desenvolvedor e estado | `Documents/Nexus/plugins/` e `Documents/Nexus/plugin-state.json` |
| Engines e modelos baixados | `engine/` e `models/` no projeto |
| Skills do projeto | `skills/` |

Os caminhos podem variar por configuração e por redirecionamento da pasta Documentos do Windows. Consulte [Dados e credenciais](../DADOS_E_CREDENCIAIS.md) para detalhes de backup e Git.

## Arquivos e comandos

Ferramentas habilitadas podem ler, criar ou editar arquivos e executar comandos no sistema. O agente também pode trabalhar fora do workspace quando a solicitação e a configuração permitem. Informe caminhos ou locais desejados claramente. Use `--read-only` na CLI para bloquear ferramentas que fazem alterações.

Plugins Python executam com as permissões do usuário. Instalações de engines e software modificam arquivos e podem alterar componentes do Windows; confirme o nome e a origem do que está sendo instalado.

## Uso de provedores e rede

- Provedor local processa a conversa no runtime configurado no computador ou na rede local.
- Provedor em nuvem recebe o conteúdo necessário para responder. Isso pode incluir texto e anexos de visão.
- Pesquisa web e leitura de links enviam consultas ou acessam as URLs solicitadas.
- Geração de imagem na nuvem só acontece após escolher explicitamente um modelo na categoria **Imagem**.

Não coloque chaves de API em prompts, Plugins não revisados, arquivos versionados ou capturas de tela públicas. As chaves configuradas ficam no armazenamento local do app.

## Acesso à rede local

O script Windows pode iniciar o servidor em `0.0.0.0:8000`, que também aceita conexões de outros dispositivos na rede. Para acesso somente neste computador, use `127.0.0.1`; revise firewall e rede se o servidor estiver exposto.

## Backup

O GitHub contém o código versionado, mas não o banco, credenciais, modelos baixados ou artefatos. Faça backup separado e protegido dos dados que deseja preservar antes de formatar ou trocar de computador.
