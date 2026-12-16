# Plugins do NexusAI

Plugins ampliam o agente com ferramentas; engines executam modelos e tarefas de mídia. São extensões diferentes e aparecem em áreas próprias de Configurações.

## Origem e diretórios

- `backend/app/plugins/system/<plugin-id>/`: plugins distribuídos com o NexusAI.
- `Documents/Nexus/plugins/<plugin-id>/`: plugins locais de desenvolvedores. A lista é redescoberta ao abrir/atualizar a área Plugins; plugins adicionados podem ser ativados sem reiniciar o NexusAI.
- Estado de ativação: `Documents/Nexus/plugin-state.json`.

O NexusAI inclui o plugin de sistema `nexus_diagnostics`, que expõe a ferramenta `plugin_nexus_diagnostics_runtime_diagnostics` para consultar versão do Python, sistema operacional e arquitetura do runtime local.

Também inclui **NexusTube** (`nexus_tube`), ativado por padrão. Ele registra as ferramentas `plugin_nexus_tube_download_youtube_video` e `plugin_nexus_tube_download_youtube_audio`; recebe links `youtube.com`/`youtu.be`, baixa MP4 ou MP3 e salva em `Documents/Nexus/videos` ou `Documents/Nexus/music`, onde os arquivos aparecem na Galeria. A conversão para MP3/MP4 usa o FFmpeg local. Instale/atualize as dependências do NexusAI e o mecanismo FFmpeg pelo Hub caso algum deles esteja ausente. O plugin não aceita links de outros sites nem busca vídeos por título.

Plugins de desenvolvedor começam desativados. A ativação importa o módulo Python e registra suas ferramentas no mesmo `ToolRegistry` usado pelo site e pela CLI. As ferramentas usam o prefixo `plugin_<plugin-id>_` para evitar colisões. Ativar ou desativar um plugin não exige escolher ferramentas manualmente.

## Criar um plugin local

Crie uma pasta com `plugin.json` e `plugin.py`:

```json
{
  "id": "minha_extensao",
  "name": "Minha extensão",
  "version": "1.0.0",
  "description": "Exemplo de extensão local.",
  "author": "Seu nome",
  "api_version": 1,
  "entrypoint": "plugin.py",
  "enabled_by_default": false
}
```

```python
def register(registrar):
    def cumprimentar(args):
        nome = str(args.get("nome", "usuário"))
        return {"mensagem": f"Olá, {nome}!"}

    registrar.register_tool(
        name="cumprimentar",
        description="Cumprimenta uma pessoa pelo nome.",
        handler=cumprimentar,
        input_schema={
            "type": "object",
            "properties": {"nome": {"type": "string"}},
        },
    )
```

O ID aceita letras minúsculas, números, hífen e sublinhado (2–48 caracteres). Nomes de ferramenta aceitam letras minúsculas, números e sublinhado. O `register` deve registrar ao menos uma ferramenta. O manifesto permite `api_version: 1`.

## Confiança e ciclo de vida

Plugins são código Python executado dentro do processo do NexusAI, com as permissões do usuário do Windows. Eles **não** rodam em sandbox. Ative apenas código que você escreveu ou revisou. Um plugin de sistema pode ser distribuído com o aplicativo e ativado por padrão; plugins de desenvolvedor ficam desligados até ativação nas Configurações ou por `python cli/assistant_cli.py plugins --enable ID`.

O gerente isola erros de carregamento, recusa entrypoints fora da pasta do plugin e remove ferramentas parcialmente registradas se a inicialização falhar. Desativar impede novas chamadas às ferramentas; reinicie o app se o plugin criou tarefas persistentes em background.

## CLI

```powershell
python cli/assistant_cli.py plugins
python cli/assistant_cli.py plugins --enable minha_extensao
python cli/assistant_cli.py plugins --disable minha_extensao
```

Web e CLI compartilham o `PluginManager` e o `ToolRegistry` do backend.
