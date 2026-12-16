# CLI para usuários

A CLI conversa pelo mesmo backend, configurações, modelos, Skills, ferramentas, Plugins e sessões do site. Use-a para inspecionar o estado do agente ou testar tarefas sem abrir o navegador.

Abra o PowerShell na raiz do projeto e defina o executável Python do ambiente:

```powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py .\cli\assistant_cli.py --help
```

## Comandos básicos

```powershell
& $py .\cli\assistant_cli.py status
& $py .\cli\assistant_cli.py models
& $py .\cli\assistant_cli.py tools
& $py .\cli\assistant_cli.py skills
& $py .\cli\assistant_cli.py plugins
& $py .\cli\assistant_cli.py sessions
```

`status` verifica o provedor selecionado e pode fazer uma chamada ao endpoint configurado. `models` lista configurações de provedores, sem mostrar o valor das chaves. `tools`, `skills` e `plugins` listam os recursos locais. `sessions` lista conversas salvas.

## Conversar

```powershell
# Inicia uma conversa interativa
& $py .\cli\assistant_cli.py chat

# Envia um único turno
& $py .\cli\assistant_cli.py chat --message 'Resuma os arquivos do projeto.'

# Inspeciona sem permitir alterações em arquivos ou no sistema
& $py .\cli\assistant_cli.py chat --read-only --message 'Leia o README e explique o projeto.'
```

Use `--attach ARQUIVO` para enviar um arquivo, `--session ID` para continuar uma conversa e `--quiet-tools` para ocultar o trace. Veja a [referência completa da CLI](../CLI.md) para todas as opções.

## Plugins

```powershell
& $py .\cli\assistant_cli.py plugins --enable minha_extensao
& $py .\cli\assistant_cli.py plugins --disable minha_extensao
```

Ativar um plugin executa o seu código local. Revise o plugin antes de ativá-lo. Consulte [Plugins](04-plugins.md) e o [guia do desenvolvedor](../PLUGINS.md).
