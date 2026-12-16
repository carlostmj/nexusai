# NexusAI — Checklist de Implementação por Etapas

Referência: [arquitetura atual do NexusAI](./NEXUSAI_ECOSYSTEM_ARCHITECTURE.md).

> Este checklist é um registro por etapas e pode conter itens históricos. Consulte os guias em `docs/` e confirme funcionalidades no código e nos testes atuais.

---

## Base Atual (Concluído)
- [x] Backend FastAPI + SQLite + SSE + Sessions + Messages + Context Engine + Memory Engine
- [x] Tool Registry dinâmico + Skills dinâmicas (`search_tools`, `search_skills`, `search_memories`)
- [x] `llama_manager.py` com troca em tempo real, perfis por modelo e suporte a `--mmproj`
- [x] Streaming UI com bloqueio visual de código e JSON de ferramentas em andamento
- [x] `Qwen3.5-4B` (`Nexus Omni` multimodal) configurado e baixado (`Qwen3.5-4B-Q4_K_M.gguf` + `mmproj`)

---

## Etapa 1 — Nexus Core: Contratos Universais & Capability Registry
**Objetivo:** Permitir que o sistema conheça modelos por *capabilities*, inputs/outputs e recursos, sem acoplar rotas ou agente a um único provedor.
- [x] Criar `ModelCapabilityContract`, `ArtifactContract` e enums de `CapabilityType` / `ArtifactKind` em `engine/core/contracts.py`
- [x] Criar `CapabilityRegistry` + `ResourceManager` (controle de VRAM/processos ativos para alternar motores locais com segurança)
- [x] Expor `capabilities`, `inputs`, `outputs` e `execution` em `/api/v1/ecosystem/overview` e `/api/v1/ecosystem/capabilities`
- [x] Criar rota `/api/v1/artifacts/{session_id}/{filename}` para servir mídias geradas por sessão
- [x] Testes unitários de roteamento por capability, ResourceManager e endpoints do ecossistema

## Etapa 2 — Model Hub, Engine Installer & Downloader Integrado
**Objetivo:** Buscar, avaliar compatibilidade com o hardware do usuário, instalar motores (`/engine/llama.cpp`, `/engine/stable-diffusion.cpp`, `/engine/whisper.cpp`) e baixar modelos direto pelo app.
- [x] Detector de hardware local (`RAM`, `GPU/VRAM` via WMI, disco livre, Vulkan/CUDA) em `engine/core/hardware.py`
- [x] Instalador de motores locais (`EngineInstaller` em `engine/hub/installer.py` + rotas `/api/v1/ecosystem/engines`)
- [x] Cliente Hugging Face Hub API (`GET /api/v1/hub/search` e `/api/v1/hub/files`)
- [x] Downloader assíncrono com progresso (`/api/v1/hub/download`, `/api/v1/hub/downloads` e cancelamento)
- [x] Aba **Model Hub** em `SettingsPage.tsx` (`/settings/hub`) com Motores Locais, compatibilidade e barra de progresso

## Etapa 3 — Engine de Geração de Imagem (`text-to-image` / `image-to-image`)
**Objetivo:** Gerar imagens localmente via `stable-diffusion.cpp` (Vulkan/CPU) ou API compatível, exibindo inline no chat.
- [x] Adapter `ImageEngineAdapter` (`engine/image/__init__.py`) para `stable-diffusion.cpp` (`sd-cli.exe` / `sd.exe`)
- [x] Integração com `ResourceManager` (pausa `llama-server` se necessário, gera imagem, libera depois)
- [x] Tool `generate_image` registrando `ArtifactContract` + renderização inline de imagens Markdown no chat (`MarkdownView.tsx`)
- [ ] Controles opcionais no chat/estúdio (resolução, steps, seed, modelo de imagem)

## Etapa 4 — Engine de Áudio (`speech-to-text` & `text-to-speech`)
**Objetivo:** Transcrever áudios enviados e gerar respostas em voz (PT-BR).
- [x] Adapter Whisper (`whisper.cpp`) para transcrição de áudio (`engine/audio/__init__.py`)
- [x] Adapter TTS (`Piper` / `Windows SAPI` fallback local) para síntese de voz `.wav`
- [x] Tools `transcribe_audio` e `text_to_speech` + player `<audio>`/`<video>` inline no chat (`MarkdownView.tsx`)
- [x] Anexos de áudio preservam bytes binários na Web e CLI; processamento Audio FX validado com Qwen local e WAV de saída verificado, incluindo preservação da taxa de amostragem da entrada
- [x] Respostas de Audio FX só exibem o link de artefato retornado pela ferramenta; links especulativos do modelo ficam retidos
- [x] Fontes retornadas por pesquisa aparecem no chat Web e na CLI; consulta real a `web_fetch` validada em ambos com Qwen local

## Etapa 5 — Engine 3D (`text-to-3d` / `image-to-3d`) & Viewer Interativo
**Objetivo:** Gerar e visualizar objetos 3D (`.glb`, `.gltf`, `.obj`) direto no navegador.
- [x] Viewer 3D interativo offline no frontend (`Model3DPreview.tsx`) para arquivos `.obj` (com rotação por mouse e download)
- [x] Adapter 3D plugável (`engine/model3d/__init__.py`) + gerador paramétrico `.obj`
- [x] Tool `generate_3d` registrada no agente

## Etapa 6 — Engine de Vídeo & Nexus Workflows (Pipelines Multi-Etapa)
**Objetivo:** Encadear múltiplos modelos e capacidades em tarefas autônomas persistentes.
- [x] Adapter de Vídeo (`engine/video/__init__.py`) + tool `generate_video` + player `<video>` inline no chat
- [x] `WorkflowEngine` (`engine/core/workflows.py` + `/api/v1/ecosystem/workflows/run`) encadeando `ArtifactContract` entre etapas
- [x] Visualizador/executor de pipeline multi-etapa na aba **Workflows** (`/settings/workflows`)

## Validações locais recentes
- [x] CLI interativa com Qwen local: chamada de ferramenta `calculate` conferida ao vivo (`43 × 17 = 731`)
- [x] CLI interativa com Qwen2.5-Coder-3B local: projeto Python criado com uma chamada `batch_operations` (3 arquivos), seguido por `run_project_tests`; `unittest` aprovou 2 testes. Execução independente dos testes e conversões CLI (0 °C → 32 °F; 32 °F → 0 °C) também passaram. Turno do agente: 49,4 s neste PC.
- [x] Web SSE com o provedor local ativo: `calculate` executou `2387 × 49`, retornou `116963` e persistiu usuário, chamada da ferramenta, resultado e resposta na sessão. Nenhum provedor de nuvem foi selecionado nesses testes.
- [x] Áudio local na CLI: Kokoro gerou WAV e Whisper (`ggml-small`) transcreveu o artefato local exato como “Teste de áudio local.”; Qwen2.5-Coder-3B chamou a ferramenta e exibiu o texto correto. Corrigidos o acesso da transcrição a URLs de artefatos, o falso negativo do Silero em fala curta audível e a classificação de “teste local de voz” como criação de projeto.
- [x] Áudio local na Web SSE: em instância temporária loopback, Kokoro gerou WAV e a etapa seguinte transcreveu a URL do artefato com Whisper local; o resultado UTF-8 persistido foi conferido exatamente como “Teste de áudio local.”.
- [x] Fluxo do agente para NexusTube: ID de vídeo alucinado convertido em pesquisa por artista; plugin simulado, sem rede nem download, e resposta limitada ao resultado verificado
- [x] Quantidade NexusTube aplicada deterministicamente: três por padrão, quantidade explícita respeitada e teto de cinco; Qwen local e handler simulado confirmaram `query=Natanzinho, limit=3`
- [x] Consulta de URL em Web SSE e CLI com Qwen local: `web_fetch` executado e fonte oficial exposta nos dois clientes
- [x] Geração de imagem local ponta a ponta via Web SSE com Qwen local e `DreamShaper8_LCM`: uma chamada `generate_image`, eventos de progresso até 100%, PNG 256×256 validado; o ResourceManager pausou o `llama-server` gerenciado e o modelo foi retomado depois. O teste levou ~93 s neste PC (RX 580 8 GB, RAM do sistema limitada); preferência salva foi restaurada e sessão de teste removida.
