# Arquitetura do NexusAI

Este documento descreve a organização atual do código. A lista de funcionalidades em andamento fica em [IMPLEMENTATION_CHECKLIST.md](IMPLEMENTATION_CHECKLIST.md); um item planejado ali não significa que esteja disponível no runtime atual.

## Visão geral

```text
Frontend React/Vite ── HTTP + SSE ── FastAPI (/api/v1)
                                           │
                       ┌───────────────────┼───────────────────┐
                       │                   │                   │
                  AgentRuntime       Ecosystem/Hub       Serviços CRUD
                       │                   │
             Contexto + memória       Engines/adapters
             Skills + ferramentas     Imagem/áudio/3D/vídeo
                       │
             Provedor de linguagem ── SQLite + arquivos locais
                       │
             Runtime local ou API compatível
```

O site e a CLI inicializam o mesmo container e usam os serviços e `AgentRuntime` compartilhados. A CLI não chama uma API web separada para conversar; isso permite validar o loop do agente sem abrir o navegador.

## Backend

- `backend/app/main.py`: aplicação FastAPI, ciclo de vida e montagem da interface compilada.
- `backend/app/api/routes/`: rotas de chat, configuração, recursos e ecossistema sob `/api/v1`.
- `backend/app/core/agent/runtime.py`: planejamento, montagem de contexto, seleção/chamada de ferramentas e resposta em streaming.
- `backend/app/engines/context/`: orçamento e montagem de contexto, compressão e memória.
- `backend/app/engines/skills/`: carregamento e registro de skills.
- `backend/app/engines/tools/`: catálogo de ferramentas, permissões e integrações locais.
- `backend/app/providers/`: configuração, registro e adaptação de provedores de linguagem.
- `backend/app/ecosystem/`: recursos de idioma, imagem, áudio, vídeo, 3D, hub e artefatos.
- `backend/app/models/` e `backend/app/storage.py`: persistência e migração de dados locais.

As rotas são organizadas pelo FastAPI e expostas em `/api/v1`. Com o servidor ativo, `/docs` mostra a especificação OpenAPI; `/api/v1/health` informa o estado do backend/provedor.

## Frontend e CLI

`frontend/src/` contém a aplicação React. O Vite gera `frontend/dist`, servido pelo FastAPI quando presente. A interface envia mensagens e recebe atualizações de geração e ferramentas via streaming.

`cli/assistant_cli.py` é o ponto de entrada da CLI modular em `cli/nexus_cli/`. Os comandos `chat`, `status`, `models`, `sessions`, `tools`, `skills` e `eval` usam a configuração/banco local. Consulte o [guia da CLI](CLI.md) para parâmetros e exemplos.

## Skills e ferramentas

Cada skill vive numa pasta sob `skills/` e descreve seu escopo em `skill.yaml` e `instructions.md`. O runtime compara a tarefa com o catálogo e pode chamar `search_skills` para descobrir outras skills durante o turno. Skills orientam o agente; ferramentas são as ações executáveis registradas em `backend/app/engines/tools/` ou por plugins.

Uma ferramenta declara nome, schema de argumentos, categoria e nível de risco. O runtime passa argumentos validados ao handler e publica o andamento/resultado para a UI ou CLI. Ferramentas disponíveis variam conforme configuração, sistema operacional, engines e provedores.

## Provedores e modelos

Os provedores de linguagem são registrados no banco local e implementam a interface comum definida em `backend/app/providers/base.py`. Adaptadores OpenAI-compatible permitem conectar runtimes locais e APIs compatíveis. A interface e a CLI compartilham a configuração ativa.

O roteamento de mídia é local-first: chat e visão podem usar o provedor configurado; imagem usa a engine local salvo quando o usuário seleciona explicitamente um modelo Ynix na categoria **Imagem**; áudio, vídeo e 3D usam engines locais. Endpoints configuráveis de vídeo/3D são limitados a loopback, IPs privados/link-local e domínios `.local`. Um `model_id` remoto sugerido pelo LLM não concede autorização para chamar a geração de imagem na nuvem.

O Model Hub administra downloads e instalações de componentes do ecossistema. Modelos pesados e executáveis não fazem parte do clone do código: instale-os pelo Hub ou siga as instruções do fornecedor, considerando memória, espaço e licença do artefato.

Plugins têm seu próprio ciclo de vida em `backend/app/plugins/`: distribuídos pelo sistema em `backend/app/plugins/system/` ou instalados localmente em `Documents/Nexus/plugins/`. O `PluginManager` registra ferramentas no mesmo `ToolRegistry` compartilhado pelo site e pela CLI. Veja o [guia de plugins](PLUGINS.md); engines e plugins são áreas separadas nas Configurações.

## Persistência

- Conversas, sessões, provedores e configurações ficam no banco configurado por `DATABASE_URL`; o default é `backend/data/database/assistant.db`.
- Workspace/uploads ficam em `Documents/Nexus/workspace/` por padrão.
- Saídas geradas ficam em `Documents/Nexus/artifacts/` por padrão.
- Logs e modelos ficam fora do histórico Git conforme as configurações e `.gitignore`.

Consulte [Dados e credenciais](DADOS_E_CREDENCIAIS.md) para caminhos, backups e regras para não publicar dados locais.

## Fluxo de uma mensagem

1. O frontend envia a mensagem ou a CLI chama o runtime diretamente. URLs explícitas são lidas com `web_fetch` antes da resposta, quando a ferramenta web está habilitada.
2. O runtime carrega sessão, contexto, memória e skills disponíveis.
3. O provedor produz texto e, quando necessário, chamadas de ferramentas.
4. O registro valida e executa cada ferramenta habilitada; atualizações seguem para a UI/CLI.
5. Mensagens e metadados são persistidos; arquivos gerados são guardados como artefatos.

Para verificar o comportamento atual, use os testes em `backend/tests` e os comandos documentados em [CLI.md](CLI.md). Recursos externos dependem da disponibilidade do modelo/provedor e do runtime local.
