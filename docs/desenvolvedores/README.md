# Documentação para desenvolvedores

Use esta trilha para entender o código e estender o NexusAI. O site e a CLI compartilham o backend, o `AgentRuntime`, o registro de ferramentas e o ciclo de vida de Plugins.

## Mapa de leitura

1. [Arquitetura do ecossistema](../NEXUSAI_ECOSYSTEM_ARCHITECTURE.md): estrutura do backend, fluxo de uma mensagem, Skills, ferramentas e armazenamento.
2. [Plugins](../PLUGINS.md): manifesto, API do registrar, origem sistema/desenvolvedor e execução de ferramentas.
3. [Instalação para desenvolvimento](../INSTALACAO.md): ambiente Python, frontend e inicialização local.
4. [Checklist de implementação](../IMPLEMENTATION_CHECKLIST.md): estado e pendências conhecidas.
5. [Dados e credenciais](../DADOS_E_CREDENCIAIS.md): políticas para armazenar dados, preparar commits e preservar segredos.

## Componentes principais

| Área | Código | Responsabilidade |
| --- | --- | --- |
| Backend HTTP | `backend/app/api/` | Rotas FastAPI para chat, configuração, ferramentas e ecossistema. |
| Agente | `backend/app/core/agent/` | Planejamento, contexto, provedor, execução e eventos. |
| Ferramentas | `backend/app/engines/tools/` | Registro central e execução de ações do agente. |
| Plugins | `backend/app/plugins/` | Descoberta, ativação e registro de ferramentas de extensões Python. |
| Engines | `backend/app/ecosystem/` | Adaptadores de modelos e mídia, recursos, progresso e artefatos. |
| Skills | `backend/app/engines/skills/`, `skills/` | Carregamento e seleção automática de instruções especializadas. |
| CLI | `cli/nexus_cli/` | Interface de terminal que usa os mesmos serviços do site. |
| Interface | `frontend/src/` | Aplicação React e áreas de Configurações. |

## Criar e validar mudanças

Para alterar a interface, compile em `frontend` com `npm run build`. Para o backend, use a suíte em `backend/tests` conforme o escopo e evite testes que contatem provedores reais ou alterem dados pessoais. Consulte a documentação de cada funcionalidade antes de mudar o contrato compartilhado.

Plugins são código confiável executado no processo principal, sem sandbox. Não carregue código de terceiros automaticamente nem registre ferramentas com nomes que contornem o namespace do plugin.
