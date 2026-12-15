# Dados locais e credenciais

O NexusAI é um aplicativo local e não inclui autenticação de usuário. O servidor padrão do script Windows escuta em `0.0.0.0:8000`; portanto, dispositivos na mesma rede podem tentar acessá-lo. Use `127.0.0.1` para acessar apenas pelo próprio computador e configure o firewall/rede conforme o ambiente.

## Onde ficam os dados

Os caminhos padrão são definidos em `backend/app/config.py` e podem ser ajustados por variáveis de ambiente:

| Dados | Local padrão |
| --- | --- |
| Banco SQLite e configuração de provedores | `backend/data/database/assistant.db` |
| Logs | `backend/data/logs/` |
| Workspace e uploads | `Documents/Nexus/workspace/` |
| Artefatos gerados (imagem, áudio, vídeo e outros) | `Documents/Nexus/artifacts/` |
| Skills instaladas no projeto | `skills/` |
| Engines e modelos baixados | `engine/` e `models/` |

No Windows, o caminho Documentos é consultado nas configurações conhecidas do perfil. `WORKSPACE_DIR`, `ARTIFACTS_DIR`, `DATABASE_URL` e outras opções podem sobrescrever os defaults pelo `.env` ou pelo ambiente do processo.

O banco local contém conversas e configurações, incluindo chaves de API de provedores configuradas no aplicativo. Trate-o como dado sensível: mantenha-o no computador, faça backup protegido e não o anexe a issues ou commits.

## O que pode ir para o GitHub

O repositório exclui `.env`, SQLite, logs, artefatos, modelos e executáveis de engines via `.gitignore`. O arquivo `.env.example` contém apenas nomes e defaults de exemplo; ele não é o arquivo para guardar chaves reais.

Antes de criar um commit:

```powershell
git status --short
git ls-files | Where-Object { ($_ -match '(^|/)\.env($|\.)' -and $_ -notmatch '(^|/)\.env\.example$') -or $_ -match '\.(db|sqlite|sqlite3|pem|key|pfx|p12)$' }
git diff --cached --stat
```

Se um segredo entrar em um commit local, removê-lo do arquivo numa alteração posterior não o apaga do histórico Git. Não envie o commit; retire o segredo do histórico e revogue/rotacione a chave no provedor. A documentação e as ferramentas de scan não devem imprimir valores de segredo.

## Permissões das ferramentas

O agente pode usar ferramentas de arquivos, comandos e integração com o Windows, dependendo do perfil e do estado das ferramentas. A configuração padrão habilita aprovação automática do shell para uso local. A CLI oferece `--read-only` para bloquear operações que alteram arquivos ou o sistema. Inspecione os comandos quando a tarefa envolve instalação, exclusão, alterações de sistema ou dados pessoais.

## Backup e troca de computador

O GitHub guarda o código versionado, não o banco local, chaves, modelos baixados, engines nem artefatos. Para trocar ou formatar o computador, faça backup separado e protegido dos itens que quiser preservar, reinstale os requisitos e clone o repositório. Não versione credenciais como forma de backup.
