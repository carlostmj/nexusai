# NEXUS AI — Universal AI Ecosystem Architecture

> **Identidade:** *One Platform. Infinite AI Possibilities.*
> Plataforma modular local-first onde múltiplos modelos, adaptadores, ferramentas e mídias cooperam através de contratos explícitos.

---

## 1. Princípios Arquiteturais

1. **Capabilities em vez de categorias fixas:** um mesmo modelo pode declarar múltiplas capacidades (ex.: `["text-generation", "image-text-to-text", "tool-calling"]`).
2. **Nenhum módulo da UI ou Workflow depende de um modelo específico:** toda chamada passa pelo **Capability Router** e por **Model Adapters** padronizados.
3. **Gerenciamento único de VRAM/RAM:** em hardware local (ex.: GPUs de 8 GB), o **Runtime / Resource Manager** garante exclusão mútua ou descarregamento controlado antes de subir outro motor pesado (ex.: pausa `llama-server` antes de rodar `stable-diffusion.cpp`).
4. **Local-first com fallback remoto opcional:** cada Adapter pode declarar `execution: ["local"]`, `["remote"]` ou ambos, usando a mesma interface.
5. **Artefatos tipados:** saídas não-textuais (imagens, áudios, vídeos, malhas 3D) trafegam como `ArtifactContract` vinculados à sessão/tarefa.

---

## 2. As 4 Camadas

| Camada | Responsabilidade | Local no Projeto |
|---|---|---|
| **1. Nexus Core** | Orquestração, Agent Runtime, Capability Registry, Router, Permissões, Tasks/Workflows, Context/Memory | `backend/app/core/`, `backend/app/contracts/`, `backend/app/engines/` |
| **2. Model Adapters** | Traduzir contratos padronizados para cada runtime (`llama.cpp`, `stable-diffusion.cpp`, `whisper.cpp`, `kokoro/piper`, `3d/video`, APIs) | `backend/app/providers/` |
| **3. Runtime & Resource Engine** | Ciclo de vida de processos (`llama-server`, `sd.exe`, etc.), detecção de hardware, fila de jobs, troca de VRAM, Model Hub Downloader | `backend/app/providers/llama_manager.py`, futuros managers + `engines/tasks/` |
| **4. User Experience (UX)** | Chat unificado com preview inline (código, imagem, áudio, vídeo, 3D `.glb`), Raciocínio ao vivo, Model Hub, Studios/Workflows | `frontend/src/` |

---

## 3. Contratos Fundamentais

### 3.1 Capability Vocabulary
- **Linguagem / Multimodal:** `text-generation`, `tool-calling`, `reasoning`, `image-text-to-text`, `document-qa`
- **Imagem:** `text-to-image`, `image-to-image`, `upscale`, `background-removal`
- **Áudio:** `speech-to-text`, `text-to-speech`, `audio-to-audio`
- **3D:** `text-to-3d`, `image-to-3d`, `mesh-processing`
- **Vídeo:** `text-to-video`, `image-to-video`, `video-to-video`

### 3.2 Model Descriptor (`ModelCapabilityContract`)
```json
{
  "id": "qwen3.5-4b",
  "name": "Nexus Omni",
  "adapter": "llama_cpp",
  "capabilities": ["text-generation", "reasoning", "tool-calling", "image-text-to-text"],
  "inputs": ["text", "image"],
  "outputs": ["text"],
  "execution": ["local"],
  "vram_estimate_mb": 3400,
  "params": {}
}
```

### 3.3 Artifact Contract (`ArtifactContract`)
```json
{
  "id": "art_...",
  "session_id": "255334578788",
  "kind": "image | audio | video | model_3d | file",
  "mime_type": "image/png",
  "path": "data/artifacts/<session_id>/...",
  "url": "/api/v1/artifacts/<id>",
  "metadata": {
    "width": 1024,
    "height": 1024,
    "model_id": "..."
  }
}
```

---

## 4. Nexus Workflows (Pipeline Multi-Modelo)

Um Workflow encadeia etapas onde a saída (`ArtifactContract` ou texto) de uma etapa alimenta a próxima, usando o **Tasks Engine** persistente:

```
Prompt do Usuário
   │
   ▼
[Planner / Agent] ──► Etapa 1: LLM refina prompt / gera especificação
                         │
                         ▼
                      Etapa 2: Adapter Capability ("text-to-image")
                         │  (Resource Manager pausa LLM se necessário -> gera PNG -> Artifact)
                         ▼
                      Etapa 3: Adapter Capability ("image-to-3d")
                         │  (Gera .glb -> Artifact)
                         ▼
                      Entrega unificada no Chat + Preview 3D/Mídia
```
