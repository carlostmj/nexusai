# Chat, modelos e visão

## Provedor e modelo

O provedor define onde a conversa é processada: pode apontar para um runtime local ou para um serviço em nuvem. Configure-o em **Configurações → Provedores**. O modelo ativo aparece no seletor junto à caixa de mensagem; escolha outro modelo ali quando quiser trocar a capacidade usada no chat.

O modo de raciocínio (quando suportado pelo modelo) controla o esforço de análise. Ele não instala modelos nem transforma um modelo sem visão em um modelo visual.

## Visão e imagens anexadas

Para interpretar uma imagem enviada no chat, o provedor e o modelo ativos precisam aceitar visão. Se não aceitarem, o NexusAI informa que a imagem não pode ser processada por aquele modelo. Escolha um modelo com visão no seletor ou conecte um provedor compatível.

As imagens anexadas a um chat podem ser enviadas ao provedor escolhido para essa conversa. Considere isso ao usar um modelo em nuvem. Para análise local, configure e selecione um modelo de visão executado no computador.

## O que é local e o que pode ir para a nuvem

- Chat e visão usam o provedor selecionado, local ou em nuvem.
- Geração de imagem usa um modelo local por padrão. Para usar um modelo Ynix, selecione-o explicitamente na categoria **Imagem**.
- Áudio, vídeo e 3D seguem engines locais; não são encaminhados automaticamente ao provedor de chat.

A seleção de um modelo de chat não autoriza chamadas de geração de imagem na nuvem. O agente não escolhe um modelo Ynix de imagem por conta própria.

## Quando uma capacidade não aparece

Consulte **Configurações → Modelos** e o **Model Hub**. Uma capacidade pode não aparecer porque nenhum modelo foi instalado, o formato não é compatível, o provedor não anunciou essa capacidade ou o hardware não atende ao modelo.

Para Engines e limites de mídia, veja [Engines e mídia](02-engines-e-midia.md). Para conexão indisponível, veja [Solução de problemas](07-solucao-de-problemas.md).
