# Solução de problemas

Comece identificando a camada afetada: interface, provedor de chat, Skill/ferramenta, engine ou arquivo de saída.

| Sintoma | Verificações |
| --- | --- |
| Página não abre | Confirme se o processo iniciou, tente `http://127.0.0.1:8000` e confira se a porta 8000 está livre. |
| Interface antiga ou em branco | No projeto a partir do código-fonte, execute `npm ci` e `npm run build` em `frontend`; reinicie o servidor. |
| Provedor offline ou erro de chave | Revise **Configurações → Provedores**, endpoint, modelo, chave e estado do serviço. `status` na CLI testa o provedor ativo. |
| Modelo responde texto, mas não entende imagem | Selecione um modelo/provedor com suporte a visão. A imagem anexada pode ser enviada ao provedor selecionado. |
| Modelo ou capacidade não aparece | Consulte **Configurações → Modelos** e o Model Hub; verifique se a categoria e o formato são compatíveis. |
| Imagem local não gera | Confira engine Stable Diffusion, modelo instalado, tamanho do modelo, espaço em disco e memória disponível. |
| Imagem na nuvem não inicia | Selecione um modelo na categoria **Imagem** e confirme que o provedor Ynix está configurado. O chat não ativa esse caminho automaticamente. |
| Voz não corresponde à voz selecionada | Kokoro/Piper exigem os respectivos modelos; sem eles, o NexusAI usa a voz disponível do Windows. |
| Transcrição falha | Transcrição exige engine `whisper.cpp` e um modelo Whisper local instalado. |
| Vídeo falha | Para animar uma imagem, confira FFmpeg. Geração por prompt exige endpoint de vídeo local configurado; endpoints públicos são recusados. |
| 3D falha | O relevo local exige imagem e modelo de profundidade. Geração neural por texto exige endpoint 3D local configurado. |
| Plugin não aparece | Confirme que a pasta contém `plugin.json` e `plugin.py` em `Documents/Nexus/plugins/<id>/`, depois reinicie. |
| Plugin aparece com erro | Leia a mensagem em **Configurações → Plugins**, revise o manifesto e o `register(registrar)` do módulo. Ative somente código revisado. |
| Skill ou ferramenta não é usada | Confirme se a ferramenta está habilitada, se a Skill foi carregada e se o modelo aceita chamadas de ferramentas. Veja o painel de raciocínio e tente pedir a tarefa de forma mais direta. |
| CLI não encontra Python | Recrie/ative o ambiente virtual conforme [Instalação](../INSTALACAO.md) e confira o caminho `backend\.venv\Scripts\python.exe`. |

## Coletar informações para investigar

1. Reproduza o problema com uma solicitação pequena e anote o horário e a etapa indicada no painel.
2. Confira **Configurações → Engines**, o modelo selecionado e a ferramenta habilitada.
3. Na CLI, rode `python cli/assistant_cli.py plugins` ou `tools` para verificar recursos locais.
4. Consulte `backend/data/logs/` e o painel de raciocínio. Remova chaves, dados pessoais e conteúdos privados antes de compartilhar logs.

Para instalar ou atualizar o projeto, siga [Instalação e configuração](../INSTALACAO.md). Para cópias de segurança, consulte [Dados e credenciais](../DADOS_E_CREDENCIAIS.md).
