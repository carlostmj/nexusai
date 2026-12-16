# Engines e mídia

Uma **engine** é o componente que executa uma capacidade especializada, como gerar imagem ou sintetizar voz. Modelos são os pesos/dados que a engine carrega. A engine e o modelo precisam estar instalados e ser compatíveis para a ferramenta funcionar.

Gerencie engines em **Configurações → Engines** e procure modelos no **Model Hub**. O estado “instalado” indica que o componente foi encontrado; não garante que todos os modelos necessários para cada tarefa estejam presentes.

## Roteamento por modalidade

| Tarefa | Execução padrão no NexusAI | O que verificar |
| --- | --- | --- |
| Conversa | Provedor escolhido (local ou nuvem) | Endpoint, modelo ativo e estado do provedor |
| Visão no chat | Mesmo provedor/modelo, se aceitar imagens | Capacidade de visão e envio da imagem ao provedor |
| Geração de imagem | Engine e modelo locais | Engine Stable Diffusion e modelo instalado |
| Imagem na nuvem | Ynix, somente após seleção explícita em **Imagem** | Modelo Ynix selecionado e provedor configurado |
| Fala (TTS) | Kokoro, Piper ou voz do Windows (local) | Modelo instalado ou suporte de voz do sistema |
| Transcrição (STT) | Whisper local | Engine `whisper.cpp` e modelo Whisper |
| Vídeo | Engine local; pode usar FFmpeg para animar uma imagem | FFmpeg, imagem de entrada ou endpoint local configurado |
| 3D | Engine local; relevo depende do modelo local e de uma imagem | Modelo de profundidade ou endpoint local configurado |

Endpoints configurados para 3D e vídeo precisam usar `localhost`, um IP privado/loopback ou um domínio `.local`. Endereços públicos são recusados.

## Instalar componentes

1. Abra **Configurações → Model Hub** e procure um modelo por capacidade.
2. Confira formato, tamanho e categoria antes de iniciar o download.
3. Para engines, use **Configurações → Engines** para consultar e instalar os executáveis disponíveis.
4. Depois da instalação, volte ao seletor ou tente a tarefa novamente.

Modelos podem ocupar bastante espaço, usar RAM/VRAM e ter licenças próprias. O Model Hub não transforma automaticamente qualquer modelo em uma engine compatível.

## Progresso e erros

O painel de raciocínio mostra a etapa e o progresso que a engine informa. Na geração local de imagem, o percentual acompanha a fração dos tensores do modelo carregados e, depois, os passos reais da amostragem. Durante a decodificação, que não expõe progresso, a barra fica indeterminada; ela chega a 100% somente depois que o arquivo é validado. Esse percentual descreve a etapa atual, não estima o tempo restante. Uma engine remota local também pode não fornecer progresso interno; nesse caso o NexusAI mostra que está aguardando e só informa conclusão depois de validar o arquivo retornado.

Falhas comuns incluem modelo ausente, formato incorreto, memória insuficiente, engine não instalada, falta de FFmpeg ou resposta inválida do endpoint. Use [Solução de problemas](07-solucao-de-problemas.md) para identificar o componente faltante.
