# Instalação e configuração do NexusAI

Este guia cobre a instalação a partir do código-fonte no Windows. Os comandos partem da raiz do projeto.

## Requisitos

- Windows 10 ou 11.
- Python 3.11+ disponível como `py` ou `python`.
- Node.js LTS e npm, necessários para compilar a interface web.
- Git, para clonar o repositório e receber atualizações.
- Espaço em disco adicional para engines e modelos que você baixar pelo NexusAI.

O uso de um modelo local também exige um runtime compatível e memória/VRAM suficientes para o modelo escolhido. Os arquivos de modelo e executáveis de engines não são distribuídos neste repositório.

## Instalar

```powershell
git clone https://github.com/carlostmj/nexusai.git
Set-Location .\nexusai

py -3.11 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -e ".[dev]"

Push-Location frontend
npm ci
npm run build
Pop-Location
```

O ambiente Python fica dentro de `backend\.venv`; dependências de desenvolvimento incluem pytest. O `npm run build` gera `frontend\dist`, que o FastAPI serve junto com a API.

## Configurar um provedor

1. Inicie um servidor de modelo compatível ou abra a interface do NexusAI.
2. Acesse **Configurações → Provedores** e selecione ou adicione um provedor.
3. Para um runtime local, informe o endpoint e o identificador de modelo aceitos por esse runtime. O padrão inicial do backend usa `http://127.0.0.1:8080`.
4. Para um provedor remoto, insira a chave na configuração local do NexusAI. Não coloque chaves em arquivos rastreados pelo Git nem em exemplos/documentação.
5. Confira a conexão pela tela de modelos ou pela CLI (`status` e `models`).

As opções de modelos, endpoints e chaves são armazenadas na configuração/banco local do aplicativo. Consulte [Dados e credenciais](DADOS_E_CREDENCIAIS.md) para entender o que deve permanecer fora do Git.

## Iniciar o site

Execute `scripts\Iniciar-Assistente.bat`. O script inicia o Uvicorn na porta `8000` e tenta disponibilizar o serviço também na rede local. Acesse <http://127.0.0.1:8000> no próprio computador.

Para iniciar manualmente, a partir da raiz:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

O endpoint de estado é `GET /api/v1/health`; a documentação OpenAPI fica em `/docs` enquanto o servidor está ativo.

## Atualizar

```powershell
git pull
.\backend\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Push-Location frontend
npm ci
npm run build
Pop-Location
```

Antes de atualizar, faça cópia dos dados locais se eles forem importantes. Não apague `backend\data`, `Documents\Nexus` ou outros diretórios de usuário durante uma atualização.

## Problemas comuns

| Sintoma | Verificação |
| --- | --- |
| `python`/`py` não encontrado | Instale Python 3.11+ e confirme que o launcher `py` ou `python` está no PATH. |
| `npm` não encontrado | Instale Node.js LTS e abra um terminal novo. |
| Interface em branco ou rota sem frontend | Rode `npm ci` e `npm run build` em `frontend`. |
| Provedor offline | Confirme se o servidor está ativo, se o endpoint/modelo estão corretos e se a porta está acessível. |
| Porta 8000 ocupada | Encerre a instância anterior com `scripts\Parar-Assistente.bat` ou identifique o processo que usa a porta. |
| Engine ou modelo ausente | Consulte o Model Hub e baixe um artefato compatível com o recurso e o hardware. |

No Windows, os scripts `.bat` e várias ferramentas do sistema são específicos da plataforma. Outros sistemas podem exigir iniciar o Uvicorn manualmente e configurar engines compatíveis.
