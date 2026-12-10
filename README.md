# dubilant

Uma ferramenta de linha de comando para baixar vídeos, com uma interface simples e consistente. O bootstrap atual oferece apenas a ajuda e a versão do programa; os fluxos de download ainda não foram implementados.

As plataformas iniciais planejadas para o MVP são Reddit e YouTube. O projeto usa yt-dlp como engine de extração e download, encapsulado na camada de infraestrutura; nenhum adapter ou fluxo de download está implementado ainda.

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

FFmpeg é um executável externo opcional para operações futuras que exijam processamento de mídia. Ele não é necessário para instalar ou executar o bootstrap.

