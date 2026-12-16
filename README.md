# dubilant

Uma ferramenta para inspecionar mídia, listar formatos disponíveis e baixar vídeos ou áudio do Reddit e do YouTube, pela linha de comando ou por uma janela, com uma interface simples e consistente.

As plataformas iniciais do MVP são Reddit e YouTube. O yt-dlp é usado como engine de extração e download, encapsulado na camada de infraestrutura.

O programa não sai do Reddit e do YouTube: um post do Reddit que aponta para outro site (inclusive imagens e galerias) é recusado como plataforma não suportada. Links do YouTube dentro de posts do Reddit continuam funcionando.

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
dubilant gui
```

Cookies de navegador são opcionais e usados somente quando `--cookies-from-browser BROWSER` é informado em `inspect`, `formats` ou `download`. Sem essa opção, dubilant não usa cookies. O programa delega a extração e descriptografia ao yt-dlp e não aceita arquivos de cookies.

`dubilant browsers` lista os navegadores suportados pelo yt-dlp e indica se o aplicativo e o perfil padrão parecem presentes. A detecção é heurística: verifica executáveis e diretórios, sem abrir bancos de cookies ou acessar Keyring; não confirma que a descriptografia ou autenticação funcionará.

No Linux, instale o extra opcional para permitir ao yt-dlp acessar GNOME Keyring quando necessário:

```bash
uv sync --locked --extra browser-cookies
```

Esse extra não é necessário para instalações padrão, e `secretstorage` só é declarado no Linux. Cookies não contornam DRM nem outras restrições de acesso; use-os apenas para mídia a que você está autorizado a acessar. Qualidade de vídeo aceita `best` ou uma resolução exata como `720p`. O modo somente áudio usa MP3 por padrão e precisa de FFmpeg.

Se o site ou CDN negar o stream com HTTP 403, o erro é identificado como uma recusa upstream; o programa não tenta contornar essa resposta.

Se um download falhar (por exemplo, a internet caiu no meio), o programa apaga os arquivos que ele criou, na janela e no terminal, e você pode tentar de novo. Arquivos que já estavam na pasta, ou criados por outros programas, ficam. Em geral, um download com parte faltando conta como falha; a exceção são transmissões ao vivo e outros downloads feitos pelo FFmpeg, ou um servidor que não informa o tamanho do arquivo, em que um arquivo incompleto pode aparecer como sucesso. Com a internet parada, o aviso de falha pode levar cerca de 80 segundos. Interromper o terminal com Ctrl+C ainda pode deixar arquivos parciais. Enquanto sobrar um arquivo parcial, o programa responde que o arquivo já existe: apague-o à mão para tentar de novo.

O nome do arquivo é simplificado em todos os sistemas: acentos são removidos (`Ação` vira `Acao`), espaços viram `_` e letras japonesas, chinesas, coreanas, cirílicas e emoji ficam de fora. O vídeo ou áudio baixado não muda.

## Janela gráfica

A janela faz o mesmo que a linha de comando, sem terminal: cole o link, veja os detalhes e formatos, escolha vídeo ou só áudio, a qualidade e a pasta, e acompanhe ou cancele o download. Ela é só em português.

| Como você instalou | Como abrir a janela |
|---|---|
| Binário no Windows | dê dois cliques em `dubilant-gui.exe` |
| Binário no Linux | rode `./dubilant` sem argumentos |
| Binário no macOS | dê dois cliques em `dubilant` (o aplicativo `dubilant.app`; veja a [primeira abertura](#macos-primeira-abertura)) |
| Código-fonte | `uv run dubilant gui` |

- O `dubilant-gui.exe` só abre o `dubilant.exe`: mantenha os dois na mesma pasta.
- A pasta sugerida é `Downloads` (ou a sua pasta pessoal, se ela não existir). A janela não guarda nenhuma escolha depois de fechada.
- O login do navegador vem sempre em "Não usar (padrão)".
- "Cancelar" interrompe o download e apaga os arquivos que ele criou. Se o FFmpeg já estiver juntando ou convertendo, essa etapa termina antes. Com a internet parada, cancelar pode levar cerca de 20 segundos.
- Uma transmissão ao vivo baixada pelo FFmpeg só para quando o FFmpeg termina.
- Fechar a janela durante um download a esconde na hora; o programa cancela e limpa em segundo plano por até 60 segundos. Passado esse limite, ele sai mesmo assim: podem sobrar arquivos parciais na pasta e o FFmpeg pode continuar rodando.
- Baixar o mesmo vídeo na mesma pasta em dois lugares ao mesmo tempo (duas janelas, ou janela e terminal) não é suportado.
- No Linux é preciso uma sessão gráfica com X11 ou XWayland. Sem tela, `dubilant gui` mostra um aviso de uma linha e sai.
- Limitação conhecida no Linux: o texto da janela sai serrilhado, e letras japonesas, chinesas, coreanas e emoji podem sumir dos títulos. Isso vem do Tk (a biblioteca que desenha a janela) do Python usado no binário, gerenciado pelo uv. O download não é afetado.
- No macOS (só Apple Silicon, macOS 12 ou mais novo), o programa foi preparado para que Cmd+Q, o menu do aplicativo e o Dock passem pela mesma pergunta de confirmação de fechar durante um download, e para que o menu de colar do campo do link abra com o clique secundário ou com Control+clique. **Isso ainda não foi visto num Mac real**: só foi testado com simulação no Linux. É possível que o Tk do Mac já converta o Control+clique em clique secundário por conta própria; nesse caso o ajuste do programa é redundante.
- Numa instalação pelo código-fonte, o Python precisa ter o Tkinter (no Python do sistema do Fedora, instale `python3-tkinter`).

Princípios
- Interface simples e previsível.
- Suporte inicial planejado para Reddit e YouTube.
- Isolamento do engine por meio das fronteiras da arquitetura.
- Configuração explícita.
- Arquitetura simples e extensível.
- Tratamento consistente de erros.

## Instalação do binário

Cada [release](https://github.com/JohnathanBarb/dubilant/releases) publica binários que não exigem Python, uv, FFmpeg nem Deno:

- `dubilant-X.Y.Z-linux-x86_64.tar.gz` (Linux x86_64, glibc 2.35 ou mais nova, por exemplo Ubuntu 22.04 ou posterior)
- `dubilant-X.Y.Z-windows-x86_64.zip` (Windows x86_64)
- `dubilant-X.Y.Z-macos-arm64.zip` (Mac com chip Apple Silicon, M1 ou mais novo, macOS 12 ou mais novo; **não há versão para Mac Intel**)
- `dubilant-X.Y.Z-macos-ffmpeg-source.tar` (o código-fonte do FFmpeg do aplicativo do macOS; só para quem quer recompilá-lo)
- `SHA256SUMS`

Confira a integridade antes de usar, com o arquivo baixado e o `SHA256SUMS` na mesma pasta:

```bash
sha256sum -c SHA256SUMS --ignore-missing         # Linux
shasum -a 256 -c SHA256SUMS --ignore-missing     # macOS
```

```powershell
# Windows: compare o hash com a linha correspondente em SHA256SUMS
Get-FileHash .\dubilant-X.Y.Z-windows-x86_64.zip -Algorithm SHA256
```

Linux:

```bash
tar -xzf dubilant-X.Y.Z-linux-x86_64.tar.gz
./dubilant-X.Y.Z-linux-x86_64/dubilant --version
```

Windows: extraia o `.zip` e execute `dubilant.exe` em um terminal, ou dê dois cliques em `dubilant-gui.exe` para abrir a [janela](#janela-gráfica). Em ambos os casos, coloque a pasta extraída no `PATH` se quiser chamar `dubilant` de qualquer lugar.

macOS:

```bash
# depois de seguir a primeira abertura abaixo, o aplicativo também roda no Terminal:
/Applications/dubilant.app/Contents/MacOS/dubilant --version
```

Sem argumentos, o `dubilant.app` abre a [janela](#janela-gráfica). Com argumentos, roda a linha de comando com a mesma saída e os mesmos códigos de saída dos outros sistemas.

### macOS: primeira abertura

O aplicativo não é assinado pela Apple, então o Mac avisa na primeira vez.

1. Baixe o arquivo `.zip` somente da página de releases deste projeto e abra-o.
2. Arraste `dubilant` para a pasta **Aplicativos**.
3. Dê dois cliques em `dubilant`. Quando o aviso aparecer, feche-o sem mover o aplicativo para o Lixo.
4. Abra **Ajustes do Sistema → Privacidade e Segurança**, role até o fim e clique em **Abrir Mesmo Assim**. O botão fica disponível por cerca de uma hora.
5. Confirme com a senha do Mac e clique em **Abrir**.

Depois disso, basta dar dois cliques. No macOS 14 ou anterior, também funciona clicar com o botão direito no aplicativo e escolher **Abrir**. Não desative a proteção do macOS (Gatekeeper) para usar o programa. Confira o SHA256 antes de abrir. Essas instruções seguem a [página de suporte da Apple](https://support.apple.com/pt-br/102445); o texto exato do aviso pode variar com a versão do macOS.

Observações:

- **FFmpeg já vem dentro do executável.** Não é preciso instalar nada para baixar só o áudio ou juntar vídeo e áudio. O binário usa o FFmpeg próprio mesmo que exista outro no `PATH`. No Linux e no Windows é um build LGPL v3; no macOS o FFmpeg é compilado neste projeto, a partir do código-fonte oficial (LGPL 2.1 ou mais nova, sem GPL). Veja `THIRD_PARTY_NOTICES.md` e a pasta `licenses/` no pacote (no repositório, em `packaging/`).
- **Deno já vem dentro do executável.** O Deno é o programa que roda o JavaScript que o yt-dlp precisa para o YouTube; os scripts de resolução (`yt-dlp-ejs`) também vão dentro. Nada é baixado durante a execução.
- **Tamanho no Linux e no Windows:** com FFmpeg e Deno, o executável (arquivo único) tem cerca de 150 MB, demora um pouco mais para abrir (cerca de 1,5 s no Linux testado) e usa cerca de 350 MB temporários enquanto roda.
- **Tamanho no macOS:** o `dubilant.app` é uma pasta dentro do `.zip`, não um arquivo único que se desempacota a cada abertura, então esses números não valem para ele. O tamanho do `.zip` e o tempo de abertura ainda não foram medidos (estimativa: cerca de 85 MB para o `.zip`); só o CI do macOS ou um Mac mostra os valores reais.
- **Windows e SmartScreen:** os dois executáveis (`dubilant.exe` e `dubilant-gui.exe`) ainda não são assinados digitalmente, então o Windows SmartScreen pode avisar sobre um aplicativo não reconhecido, e alguns antivírus podem marcá-los como suspeitos. Confira o SHA256 antes de executar.
- **Linux e `/tmp`:** o executável extrai arquivos temporários ao iniciar. Se `/tmp` estiver montado com `noexec`, defina outro diretório, por exemplo `TMPDIR="$HOME/.cache/dubilant-tmp" ./dubilant ...` (o diretório precisa existir).
- **Cookies de navegador no Linux:** o binário Linux já inclui `secretstorage`. O binário Windows não inclui.
- **Versão do yt-dlp:** o yt-dlp fica embutido no binário. Quando um site mudar, atualize para o release mais recente.
- **macOS:** o aplicativo (`dubilant.app`) traz FFmpeg e Deno dentro. Só existe para Apple Silicon (arm64); não há versão para Mac Intel, nem para Linux ou Windows arm64. O código-fonte do FFmpeg compilado vem no `.tar` do release.
- **Cookies de navegador no macOS:** com Chrome, Edge, Brave e parecidos, o macOS pede permissão para ler a chave do navegador no Chaveiro; se você recusar, os cookies não são lidos. Com o Firefox, não se espera nenhum pedido. Com o Safari, o macOS protege o arquivo e pode ser preciso dar "Acesso Total ao Disco" ao programa. O binário do macOS não inclui `secretstorage`. A janela só detecta navegadores instalados em `/Applications` (não em `~/Applications`).
- **Linux arm64 e Windows arm64** continuam sem binário.

## Desenvolvimento

Requisitos: Python 3.13 ou superior e [uv](https://docs.astral.sh/uv/).

```bash
uv sync --locked
uv run dubilant --help
uv run dubilant --version
```

FFmpeg é um executável externo. Não é necessário para instalar o programa, inspecionar mídia ou listar formatos; downloads somente de áudio e combinações de streams de vídeo podem exigir FFmpeg.

Numa instalação a partir do código-fonte, o YouTube também precisa do [Deno](https://docs.deno.com/runtime/getting_started/installation/) 2.3 ou mais novo instalado; sem ele, formatos podem faltar. Os binários já trazem o seu.

Verificações antes de abrir um pull request:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
uv run pytest
```

### Atalhos com Just

O [Just](https://just.systems/) vem como dependência de desenvolvimento, então o `uv sync --locked` já o instala (se você tiver o `just` no sistema, pode usá-lo direto). Os comandos ficam no `Justfile`:

```bash
uv run just          # lista os comandos
uv run just check    # ruff, formatação, pyrefly e pytest
```

| Comando | O que faz |
| --- | --- |
| `just setup` | instala as dependências travadas |
| `just gui` | abre a janela |
| `just run --help` | roda o programa no terminal (Linux e macOS; no Windows use `uv run dubilant`) |
| `just test [args]` | roda o pytest; os argumentos vão para ele |
| `just lint`, `just format-check`, `just typecheck` | cada verificação separada |
| `just format`, `just fix` | formata e aplica as correções do Ruff |
| `just check` | todas as verificações acima |
| `just binary`, `just package`, `just glibc` | gera, empacota e confere o binário (Linux, Windows e macOS; `glibc` só no Linux) |

Se o `just gui` disser que o Python não tem Tkinter, instale-o (no Fedora: `sudo dnf install python3-tkinter`) ou, sem instalar nada no sistema, deixe o uv usar o próprio Python dele, que já vem com Tkinter: `uv run --managed-python dubilant gui`. Esse segundo comando recria o `.venv` com o Python do uv.

No macOS, `just binary` precisa de um Mac Apple Silicon com as ferramentas de linha de comando do Xcode (`xcode-select --install`) e do `pkg-config` (instalado à parte, por exemplo com `brew install pkgconf`; ele não vem com o Xcode); ele compila o FFmpeg a partir do código-fonte (leva alguns minutos) e gera o `dist/dubilant.app`. No Windows os comandos rodam no PowerShell. `just binary` precisa de uma tela; num Linux sem ela, use `xvfb-run -a just binary`.

### Gerar o binário localmente

O PyInstaller fica no grupo de dependências `build`, que o `uv sync` padrão não instala:

```bash
uv sync --locked --group build --extra browser-cookies   # Linux (sem --extra no Windows e no macOS)
uv run --no-sync python packaging/build.py fetch-ffmpeg   # baixa o FFmpeg fixado e confere o SHA256 (no macOS, os 3 códigos-fonte)
uv run --no-sync python packaging/build.py compile-ffmpeg # só no macOS: compila LAME, Opus e FFmpeg
uv run --no-sync python packaging/build.py build --dist-dir dist --work-dir build   # no macOS: --secretstorage forbidden
uv run --no-sync python packaging/build.py smoke dist/dubilant      # no macOS: dist/dubilant.app
uv run --no-sync python packaging/build.py package dist/dubilant --out-dir release   # no macOS: dist/dubilant.app
uv run --no-sync python packaging/build.py glibc dist/dubilant --max 2.35  # só no Linux
```

Use `--no-sync` para que o `uv run` não ressincronize o ambiente antes de executar. Só o `fetch-ffmpeg` usa a rede. O teste de fumaça também abre a janela uma vez, então precisa de uma tela (no Linux sem tela, rode-o com `xvfb-run -a`). Ele não usa a rede nem baixa mídia: ele testa o FFmpeg embutido com vídeo e áudio sintéticos e roda os scripts do YouTube no Deno embutido com um exemplo local.

## Processo de release

Os workflows ficam em `.github/workflows/`: `ci.yml` (testes, Ruff e Pyrefly em PRs e na `main`, mais o build dos binários), `build-binaries.yml` e `checks.yml` (reutilizados) e `release.yml` (publicação manual). As especificações estão em `specs/features/003-binary-distribution.md` e, para o macOS, `specs/features/005-macos-support.md` (com a lista de verificação manual num Mac).

### Configuração única (feita pelo dono do repositório)

O release envia o commit de versão e a tag diretamente para a `main`, que é protegida. Para isso o workflow usa uma deploy key, e não o `GITHUB_TOKEN` padrão. Nenhuma chave é guardada no repositório.

1. Gere um par de chaves ed25519 sem senha, fora do repositório:

   ```bash
   ssh-keygen -t ed25519 -N "" -C "dubilant-release" -f dubilant_release_key
   ```

2. Em **Settings → Deploy keys → Add deploy key**, cole o conteúdo de `dubilant_release_key.pub` e marque **Allow write access**.
3. Em **Settings → Secrets and variables → Actions → New repository secret**, crie `RELEASE_DEPLOY_KEY` com o conteúdo completo do arquivo privado `dubilant_release_key`.
4. Apague os dois arquivos locais da chave.
5. Em **Settings → Rules → Rulesets**, edite o ruleset da `main` e adicione a deploy key à lista de bypass. Se existir um ruleset de tags para `v*`, faça o mesmo nele.

Atenção: a documentação do GitHub consultada lista "Deploy keys" como ator de bypass de rulesets apenas no GitHub Enterprise Server. Esta opção ainda não foi verificada no github.com para este repositório. Se ela não aparecer na lista de bypass, o plano precisa mudar (por exemplo, para um GitHub App com permissão de bypass). Avise antes do primeiro release.

### Revisar o FFmpeg a cada release

A versão do FFmpeg embutido está fixada em `packaging/ffmpeg.toml` (tag, nomes dos arquivos e SHA256). **O Dependabot não acompanha esse arquivo**, então confira antes de cada release:

1. Procure correções de segurança no FFmpeg e um build mensal mais novo em [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds/releases). Use sempre o último build de um mês (guardado por dois anos), a variante `lgpl-shared`, nunca `latest`, GPL ou nonfree.
2. Atualize `packaging/ffmpeg.toml` com os hashes do `checksums.sha256` daquele release, conferidos com `sha256sum` nos arquivos baixados.
3. Atualize `packaging/THIRD_PARTY_NOTICES.md` (um teste falha se ele divergir dos valores fixados) e, se mudarem, os textos em `packaging/licenses/`.

O build fixado atual deve deixar de existir por volta de novembro de 2028.

### Atualizar o yt-dlp, o Deno e o yt-dlp-ejs

As três versões andam juntas: ao atualizar o yt-dlp, ajuste `yt-dlp-ejs` (dependência do programa) e `deno` (grupo `build`) para as versões que o novo yt-dlp fixa (um teste falha se divergirem) e atualize `packaging/THIRD_PARTY_NOTICES.md` e os textos em `packaging/licenses/`.

### Publicar uma versão

Em **Actions → Release → Run workflow**, na branch `main`:

- `bump`: `patch`, `minor`, `major` ou `current` (publica a versão atual sem alterá-la).
- `version` (opcional): versão explícita `X.Y.Z`, sem prefixo `v`; tem precedência sobre `bump`. A primeira release é `1.0.0`, então use `version: 1.0.0`.

O workflow calcula a versão, falha se a tag `vX.Y.Z` já existir, roda os testes e a verificação de qualidade, gera e testa os binários nos três sistemas (Linux, Windows e macOS Apple Silicon) e só então cria o commit `Release vX.Y.Z` (apenas `pyproject.toml` e `uv.lock`), a tag anotada `vX.Y.Z` (enviados juntos por `git push --atomic`) e o GitHub Release com os pacotes dos três sistemas, o código-fonte do FFmpeg do macOS e `SHA256SUMS`. Se algo falhar antes da publicação, nada é commitado, marcado ou publicado. Se a `main` receber outro commit durante a execução, o envio é recusado e nada é publicado: rode o workflow de novo.

Se a falha ocorrer só ao criar o GitHub Release (depois do envio do commit e da tag), o commit e a tag já existem. Nesse caso, crie o release manualmente a partir dos artefatos `release-assets` da execução ou apague a tag e repita o processo.
