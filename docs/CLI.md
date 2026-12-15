# CLI do NexusAI

A CLI fica em `cli/assistant_cli.py` e chama o mesmo `AgentRuntime`, serviços e banco local usados pelo site. Ela permite testar o agente sem abrir o navegador e compartilha provedores, sessões, skills e ferramentas com a interface web.

Execute os comandos a seguir a partir da raiz do projeto:

```powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py .\cli\assistant_cli.py --help
```

## Comandos

```powershell
& $py .\cli\assistant_cli.py status
& $py .\cli\assistant_cli.py models
& $py .\cli\assistant_cli.py tools
& $py .\cli\assistant_cli.py skills
& $py .\cli\assistant_cli.py sessions
```

- `status`: testa a conexão com o provedor ativo (ou com o selecionado em `--provider`).
- `models`: lista provedores/modelos locais e remotos. Mostra se há chave configurada, nunca o valor da chave.
- `tools`: lista ferramentas e o estado habilitado/desabilitado.
- `skills`: lista skills carregadas e prioridade.
- `sessions`: lista sessões persistidas no banco local.
- `chat`: conversa interativamente ou executa um único turno com `--message`.
- `eval`: roda a avaliação disponível para o provedor indicado.

## Conversar

Inicie um chat interativo:

```powershell
& $py .\cli\assistant_cli.py chat
```

Envie um turno e encerre:

```powershell
& $py .\cli\assistant_cli.py chat --message 'Resuma os arquivos do projeto.'
```

Continue uma sessão existente ou escolha um provedor configurado:

```powershell
& $py .\cli\assistant_cli.py chat --session ID_DA_SESSAO
& $py .\cli\assistant_cli.py chat --provider ynix_ai --effort high --message 'Explique esta tarefa.'
```

Anexe um ou mais arquivos; o argumento pode ser repetido:

```powershell
& $py .\cli\assistant_cli.py chat --message 'Analise os arquivos' --attach '.\docs\CLI.md' --attach '.\README.md'
```

Opções relevantes de `chat`:

| Opção | Efeito |
| --- | --- |
| `--provider ID` | Usa um provedor previamente configurado. |
| `--session ID` | Continua uma sessão existente. |
| `--effort` | Aceita `disabled`, `fast`, `medium` ou `high`, se o provedor/modelo oferecer suporte. |
| `--quiet-tools` | Oculta o trace das chamadas de ferramenta. |
| `--no-context` | Desativa memória, contexto e seleção automática de skills para o turno. |
| `--read-only` | Executa em modo somente leitura, bloqueando ferramentas que alteram arquivos ou o sistema. |
| `--system-prompt TEXTO` | Acrescenta uma instrução de sistema ao chat. |
| `--attach ARQUIVO` | Anexa um arquivo; pode ser usado mais de uma vez. |

O padrão é execução automática das ferramentas habilitadas. Use `--read-only` para inspeção conservadora. O acesso a arquivos também respeita as regras de caminho do agente. Revise os argumentos antes de pedir operações que instalem software, alterem arquivos ou modifiquem o Windows.

## Mesma configuração do site

A CLI não tem uma configuração de provedores separada. Configure modelos, endpoints e chaves em **Configurações → Modelos** no site; depois use `models` e `status` na CLI para conferir o estado. Os dados vêm do mesmo SQLite configurado pelo backend.
