# Gerenciamento de modelos locais

O NexusAI mantém os arquivos GGUF instalados no catálogo e carrega cada modelo quando uma conversa precisa dele. O llama.cpp roda em modo roteador: recebe o nome do modelo em cada solicitação, carrega modelos sob demanda e pode manter mais de um carregado quando a memória permite.

## Fila e memória

O Nexus detecta a VRAM e escolhe um limite inicial de modelos carregados. O roteador mede a memória dos modelos e descarrega os menos usados quando precisa abrir espaço, preservando os que ainda estão processando. A margem padrão deixa 1 GiB livre na GPU. Cada modelo aceita uma geração por vez; pedidos simultâneos são enfileirados pelo servidor local.

Depois de cinco minutos sem uso, o servidor suspende o modelo ocioso para liberar memória. A próxima conversa o acorda automaticamente. Configure o período em segundos com `LLAMA_KEEP_ALIVE_SECONDS`. Você também pode ajustar `LLAMA_ROUTER_MAX_MODELS` e `LLAMA_ROUTER_MEMORY_MARGIN_MB` no `.env`. Os perfis do roteador são gerados dinamicamente em `Documentos/Nexus/runtime` e atualizados quando o catálogo é consultado. O Nexus calcula tamanho pelo arquivo, lê o limite de contexto do cabeçalho GGUF e estima capacidades por metadados e pelo nome. Você pode corrigir nome, capacidades e parâmetros na configuração do modelo; esses ajustes ficam salvos para aquele modelo.

Modelos diferentes podem ter recursos, templates e desempenho distintos. Uma recomendação de hardware é uma estimativa: contexto alto, geração paralela e engines de imagem podem aumentar bastante o uso de memória. O limite de modelos e a margem de memória podem ser ajustados no `.env`.

## Limitações

O limite de modelos carregados depende da memória detectada, e o roteador pode manter apenas um modelo em máquinas menores. Projetores multimodais também usam memória; confira as recomendações antes de carregar modelos de visão junto com outros modelos pesados.
