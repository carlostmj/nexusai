# NexusAI

Assistente de IA local com interface web e CLI sobre o mesmo backend. O NexusAI combina provedores locais e compatíveis com a API da OpenAI, ferramentas, skills, memória, pesquisa na web e geração de mídia. Recursos que dependem de modelos ou motores específicos só ficam disponíveis quando esses componentes estão instalados e configurados.

## O que o NexusAI oferece

- Chat web com streaming, histórico e painel de execução das ferramentas.
- CLI que usa o mesmo `AgentRuntime` do site; inclui conversa, status, modelos, ferramentas, skills e avaliação.
- Seleção automática de skills por tarefa, com pesquisa no catálogo quando necessário.
- Provedores locais e remotos, configurados pela interface de modelos, com pesquisa web e leitura automática de links enviados.
- Ferramentas para arquivos, código, pesquisa e operações no Windows, além de recursos de áudio, imagem, vídeo e 3D conforme os motores disponíveis.
- Model Hub para consultar e baixar componentes compatíveis.

### Roteamento por modalidade

- **Chat e visão:** usam o provedor selecionado, local ou em nuvem.
- **Geração de imagem:** local por padrão; um modelo Ynix na nuvem só é usado depois de selecionado na categoria **Imagem**.
- **Áudio (fala e transcrição), vídeo e 3D:** executados por engines locais. Endpoints de 3D/vídeo aceitam apenas `localhost`, IP privado/de loopback ou domínio `.local`.
- IDs de modelo enviados pelo LLM não ativam provedores de mídia em nuvem. Isso evita chamadas remotas inesperadas; geração de imagem na nuvem depende da preferência salva pelo usuário.

Engines e plugins têm áreas separadas em Configurações. Engines rodam modelos; plugins estendem as ferramentas do agente. Consulte [Plugins](docs/PLUGINS.md) para criar uma extensão local e entender o ciclo de vida.

## Início rápido no Windows

Requisitos: Windows 10/11, Python 3.11 ou superior e Node.js LTS. O GitHub contém o código-fonte; os bancos locais, credenciais, engines e pesos dos modelos ficam fora do repositório.

```powershell
git clone https://github.com/carlostmj/nexusai.git
cd nexusai

py -3.11 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -e ".[dev]"

cd frontend
npm ci
npm run build
cd ..

.\scripts\Iniciar-Assistente.bat
```

Abra <http://127.0.0.1:8000>. Configure o provedor em **Configurações → Provedores** e escolha o modelo no seletor da conversa. Um servidor local, como `llama.cpp`, precisa estar ativo e apontado para a URL correta; provedores remotos precisam de uma chave inserida nas configurações locais.

Comece pelo [índice da documentação](docs/README.md), que organiza guias de usuário e desenvolvimento por assunto. Para começar agora: [primeiros passos](docs/usuario/00-primeiros-passos.md), [chat e modelos](docs/usuario/01-chat-modelos-visao.md), [engines e mídia](docs/usuario/02-engines-e-midia.md), [CLI](docs/usuario/05-cli.md) ou [solução de problemas](docs/usuario/07-solucao-de-problemas.md).

## Skills

As skills ficam em `skills/`. Cada pasta tem `skill.yaml` (identidade, gatilhos e metadados) e `instructions.md` (orientações operacionais); algumas também incluem referências. O agente seleciona skills pelo conteúdo da tarefa e pode consultar `search_skills`. Não é necessário escolher uma skill manualmente.

## Dados locais e segurança

O `.gitignore` exclui configuração `.env`, banco de dados, logs, mídia gerada, modelos e binários de engines. Essas exclusões protegem os dados locais contra commits acidentais; elas não apagam arquivos. Consulte [dados e credenciais](docs/DADOS_E_CREDENCIAIS.md) antes de fazer alterações no ignore ou preparar um novo commit.

O servidor iniciado pelo script do Windows escuta em todas as interfaces de rede (`0.0.0.0:8000`) para permitir acesso pela rede local. Use o endereço `127.0.0.1` para acesso apenas neste computador; em redes compartilhadas, restrinja a exposição pela configuração de rede/firewall.

## Desenvolvimento e validação

```powershell
# Backend
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q

# Frontend
cd frontend
npm run build
```

O checklist de implementação registra funcionalidades e pendências conhecidas. Contribuições devem evitar enviar bancos, arquivos `.env`, chaves, modelos ou dados pessoais.
