# Nexus Local AI — Local AI Assistant Framework

Assistente de IA local modular, inspirado na experiência do ChatGPT, com backend **FastAPI + SQLite + Pydantic** orquestrando provedores LLM locais (`llama.cpp`, LM Studio, Ollama, OpenAI-compatible), contexto dinâmico, compactação estruturada, memória persistente, skills carregadas sob demanda, ferramentas seguras e CLI compartilhada.

## Como Iniciar

1. **Inicie o servidor do modelo local** (por exemplo, `V:\Dev\llama\Iniciar-Llama-Server.bat` na porta `8080`).
2. **Inicie o Nexus Local AI**:
   - Execute `scripts\Iniciar-Assistente.bat`
   - Acesse no navegador: **http://127.0.0.1:8000**

## Skills e pesquisa automática

Com o contexto ativo, o Nexus combina até três especialidades a partir do pedido e dos nomes dos anexos. O modelo pode consultar o catálogo com `search_skills` durante a tarefa. O painel da conversa mostra quais especialidades foram usadas. Em **Configurações → Skills**, as alterações e o estado de cada skill ficam salvos no disco.

| Pedido | Especialidades esperadas |
| --- | --- |
| Otimize a API FastAPI com Python e pytest | Python, APIs e desempenho |
| Faça engenharia reversa de um arquivo binário | Engenharia reversa e formatos de arquivo |
| Analise uma planilha CSV em Python | Dados e Python |

O modelo pode chamar `web_search` quando faltar informação pública. Para algumas perguntas atuais ou quando a resposta expressa incerteza, o agente também pode iniciar uma busca automaticamente. As consultas são enviadas ao DuckDuckGo e o Nexus pode ler páginas dos resultados. Para restringir o turno aos dados disponíveis, escreva “sem internet”. Para uma pesquisa local, use “pesquise nos arquivos”.

Cada pasta em `skills/` contém um `skill.yaml` com identificação, gatilhos e ferramentas e um `instructions.md` com orientações. Use expressões específicas do domínio. A prioridade desempata correspondências de mesma pontuação.

## Pastas e programas do Windows

O Nexus reconhece o destino em pedidos como “Na Área de Trabalho crie um projeto Loja” ou “Procure planilhas nos Downloads”. Também aceita caminhos locais, por exemplo `"D:\Meus Projetos"`. Use aspas em caminhos com espaços. Para continuar no destino do pedido anterior, mantenha o contexto ativo e diga “continue nessa pasta”.

A ferramenta `windows_package` usa WinGet para localizar, consultar, baixar ou instalar um pacote pelo ID. Downloads vão para a pasta indicada ou para Downloads. A ferramenta `hyper_v` consulta ou ativa o recurso sem reiniciar o PC. Instalações e recursos dependem das permissões do processo, da edição do Windows e dos pacotes disponíveis. O modo somente leitura exclui as duas ferramentas.

## CLI Compartilhada

```powershell
cd V:\Dev\local-ai-assistant
.\backend\.venv\Scripts\python.exe .\cli\assistant_cli.py status
.\backend\.venv\Scripts\python.exe .\cli\assistant_cli.py chat
```

## Testes Automatizados

```powershell
cd V:\Dev\local-ai-assistant
.\backend\.venv\Scripts\pytest.exe backend\tests -v
```
