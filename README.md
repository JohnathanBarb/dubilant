# dubilant

Uma ferramenta de linha de comando para inspecionar mídia, listar formatos disponíveis e baixar vídeos ou áudio do Reddit e do YouTube, com uma interface simples e consistente.

As plataformas iniciais do MVP são Reddit e YouTube. O yt-dlp é usado como engine de extração e download, encapsulado na camada de infraestrutura.

## Comandos

```bash
dubilant inspect 'https://www.youtube.com/watch?v=...'
dubilant formats 'https://www.youtube.com/watch?v=...'
dubilant download 'https://www.youtube.com/watch?v=...' --quality 720p --output ./downloads
dubilant download 'https://www.reddit.com/r/.../comments/.../' --audio-only --audio-format mp3
```

Downloads aceitam URLs públicas do Reddit e do YouTube. O programa não configura credenciais nem contorna autenticação ou restrições de acesso. Qualidade de vídeo aceita `best` ou uma resolução exata como `720p`. O modo somente áudio usa MP3 por padrão e precisa de FFmpeg.

Se o site ou CDN negar o stream com HTTP 403, o erro é identificado como uma recusa upstream; o programa não tenta contornar essa resposta.

Princípios
- Interface simples e previsível.
- Suporte inicial planejado para Reddit e YouTube.
- Isolamento do engine por meio das fronteiras da arquitetura.
- Configuração explícita.
- Arquitetura simples e extensível.
- Tratamento consistente de erros.

## Desenvolvimento

Requisitos: Python 3.13 ou superior e [uv](https://docs.astral.sh/uv/).

```bash
uv sync --locked
uv run dubilant --help
uv run dubilant --version
```

FFmpeg é um executável externo. Não é necessário para instalar o programa, inspecionar mídia ou listar formatos; downloads somente de áudio e combinações de streams de vídeo podem exigir FFmpeg.

