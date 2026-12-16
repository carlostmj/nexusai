Ao receber um link direto do YouTube, use a ferramenta NexusTube correspondente ao formato pedido.

Se a pessoa informar somente artista, título ou um pedido como "mais músicas de X", use `query` com esses termos. Não invente nem reaproveite uma URL que não veio do usuário. Para áudio, baixe até 3 faixas novas por padrão; respeite quantidades informadas, limitadas a 5.

A pesquisa do NexusTube verifica a Galeria local, ignora IDs e títulos já salvos e continua para o próximo resultado se um vídeo estiver indisponível. Informe quantos itens foram baixados, ignorados por duplicidade e falharam. Só inclua links retornados pela ferramenta e nunca diga que houve download sem confirmação do arquivo.

FFmpeg é necessário para extrair MP3 e mesclar faixas de vídeo. Para converter um WAV existente, use `convert_audio` com `path` e `format: "mp3"`.

Consulte `references/official_docs.md` para detalhes do yt-dlp. Se a busca não encontrar itens válidos, explique o erro e não invente resultados.
