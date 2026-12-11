# dubilant

Uma ferramenta de linha de comando para inspecionar mídia, listar formatos disponíveis e baixar vídeos ou áudio do Reddit e do YouTube, com uma interface simples e consistente.

As plataformas iniciais do MVP são Reddit e YouTube. O yt-dlp é usado como engine de extração e download, encapsulado na camada de infraestrutura.

## Comandos

```bash
dubilant inspect 'https://www.youtube.com/watch?v=...'
dubilant inspect 'https://www.youtube.com/watch?v=...' --cookies-from-browser brave
dubilant formats 'https://www.youtube.com/watch?v=...'
dubilant formats 'https://www.youtube.com/watch?v=...' --cookies-from-browser brave
dubilant download 'https://www.youtube.com/watch?v=...' --quality 720p --output ./downloads
dubilant download 'https://www.reddit.com/r/.../comments/.../' --audio-only --audio-format mp3
dubilant download 'https://www.reddit.com/r/.../comments/.../' --cookies-from-browser brave
dubilant browsers
```

Cookies de navegador são opcionais e usados somente quando `--cookies-from-browser BROWSER` é informado em `inspect`, `formats` ou `download`. Sem essa opção, dubilant não usa cookies. O programa delega a extração e descriptografia ao yt-dlp e não aceita arquivos de cookies.

`dubilant browsers` lista os navegadores suportados pelo yt-dlp e indica se o aplicativo e o perfil padrão parecem presentes. A detecção é heurística: verifica executáveis e diretórios, sem abrir bancos de cookies ou acessar Keyring; não confirma que a descriptografia ou autenticação funcionará.

No Linux, instale o extra opcional para permitir ao yt-dlp acessar GNOME Keyring quando necessário:

```bash
uv sync --locked --extra browser-cookies
```

Esse extra não é necessário para instalações padrão, e `secretstorage` só é declarado no Linux. Cookies não contornam DRM nem outras restrições de acesso; use-os apenas para mídia a que você está autorizado a acessar. Qualidade de vídeo aceita `best` ou uma resolução exata como `720p`. O modo somente áudio usa MP3 por padrão e precisa de FFmpeg.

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

