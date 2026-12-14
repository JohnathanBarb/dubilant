"""The window's words, all in Brazilian Portuguese; nothing here imports tkinter."""

from dubilant.application.browser_cookies import BrowserAvailability
from dubilant.domain.errors import (
    AuthenticationRequired,
    DownloadCancelled,
    DownloadFailed,
    DubilantError,
    FormatUnavailable,
    InvalidBrowserConfiguration,
    InvalidDownloadOptions,
    InvalidMediaUrl,
    MediaUnavailable,
    MissingDependency,
    OutputAlreadyExists,
    OutputDirectoryError,
    UnsupportedPlatform,
)
from dubilant.domain.models import DownloadProgress, MediaFormat, MediaInfo
from dubilant.presentation.formatting import format_bytes, format_duration, safe_terminal_text

WINDOW_TITLE = "dubilant"
LINK = "Link do vídeo"
DETAILS_BUTTON = "Ver detalhes"
BROWSER = "Login do navegador"
NO_BROWSER = "Não usar (padrão)"
BROWSER_FOUND = "(encontrado)"
BROWSER_HELP_BUTTON = "(?)"
BROWSER_HELP = (
    "O login salvo no navegador é usado só para conteúdo que você tem permissão para "
    "acessar. Ele não contorna DRM (proteção contra cópia). Um navegador encontrado não "
    "garante que os cookies (dados do login) possam ser lidos."
)
TITLE = "Título"
PLATFORM = "Plataforma"
DURATION = "Duração"
AUTHOR = "Autor"
AVAILABILITY = "Disponibilidade"
UNKNOWN_MALE = "Desconhecido"
UNKNOWN_FEMALE = "Desconhecida"
FORMAT_COLUMNS = ("ID", "Extensão", "Resolução", "Vídeo", "Áudio", "Tamanho aprox.")
VIDEO_MODE = "Vídeo"
AUDIO_MODE = "Só áudio"
QUALITY = "Qualidade"
BEST_QUALITY = "Melhor disponível"
AUDIO_FORMAT = "Formato do áudio"
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
FOLDER = "Salvar em"
CHOOSE_FOLDER = "Escolher..."
CHOOSE_FOLDER_TITLE = "Escolher pasta"
CUT = "Recortar"
COPY = "Copiar"
PASTE = "Colar"
DOWNLOAD_BUTTON = "Baixar"
CANCEL_BUTTON = "Cancelar"
FILE = "Arquivo"

STATUS_READY = "Status: pronto."
STATUS_LOADING = "Status: carregando..."
STATUS_INSPECTING = "Status: buscando detalhes..."
STATUS_INSPECTED = "Status: detalhes carregados."
STATUS_INSPECTION_CANCELLED = "Status: busca cancelada."
STATUS_DOWNLOADING = "Status: Baixando..."
STATUS_MERGING = "Status: Finalizando (juntando áudio e vídeo)..."
STATUS_CONVERTING = "Status: Convertendo o áudio..."
STATUS_CANCELLING = "Status: Cancelando..."
STATUS_CANCELLING_AFTER_FFMPEG = (
    "Status: Cancelando... A finalização em andamento precisa terminar antes."
)
STATUS_DONE = "Status: Concluído"

ERROR_TITLE = "Erro"
UNEXPECTED_ERROR = "Erro inesperado"
ERROR_DETAILS = "Detalhes"
CLOSE = "Fechar"
QUIT_TITLE = "Sair"
QUIT_QUESTION = "Cancelar o download e sair?"

# The words of Tk's own dialogs: its Python builds for Linux ship without translations. The
# keys are Tk's source strings; "&" marks the shortcut letter.
DIALOG_TRANSLATIONS = {
    "&Yes": "&Sim",
    "&No": "&Não",
    "&OK": "&OK",
    "&Cancel": "&Cancelar",
    "&Directory:": "&Pasta:",
    "&Selection:": "&Seleção:",
    "&Open": "&Abrir",
    "Open": "Abrir",
    "Choose Directory": "Escolher pasta",
    "Show &Hidden Directories": "Mostrar pastas &ocultas",
    'Directory "%1$s" does not exist.': 'A pasta "%1$s" não existe.',
    'Cannot change to the directory "%1$s".\nPermission denied.': (
        'Não foi possível abrir a pasta "%1$s".\nPermissão negada.'
    ),
    'Invalid file name "%1$s".': 'Nome inválido: "%1$s".',
}

GENERIC_ERROR = "Não foi possível concluir a operação."
ERROR_MESSAGES: dict[type[DubilantError], str] = {
    InvalidMediaUrl: "O link não parece válido. Copie o endereço completo do vídeo.",
    UnsupportedPlatform: "Só links do YouTube e do Reddit são aceitos.",
    InvalidDownloadOptions: "Alguma opção do download não é válida.",
    InvalidBrowserConfiguration: "Esse navegador não pode ser usado para o login.",
    MediaUnavailable: (
        "Não foi possível abrir esse vídeo. Confira sua internet; ele também pode ter "
        "sido removido ou ser privado."
    ),
    AuthenticationRequired: (
        "O site pediu login para esse vídeo. Se você tem acesso a ele, escolha seu navegador "
        'em "Login do navegador" e tente de novo.'
    ),
    FormatUnavailable: "Essa qualidade não existe para esse vídeo. Escolha outra.",
    MissingDependency: "Falta um componente necessário (FFmpeg ou Deno).",
    OutputDirectoryError: "Não foi possível gravar na pasta escolhida.",
    OutputAlreadyExists: "Esse arquivo já existe na pasta e não foi alterado.",
    DownloadFailed: "O download falhou. Tente de novo.",
    DownloadCancelled: "Download cancelado. Nenhum arquivo foi mantido.",
}


def error_message(error: DubilantError) -> str:
    """The message of the error's class, or of the closest class that has one."""
    for error_class in type(error).__mro__:
        if issubclass(error_class, DubilantError) and error_class in ERROR_MESSAGES:
            return ERROR_MESSAGES[error_class]
    return GENERIC_ERROR


def describe_error(error: Exception) -> tuple[str, str]:
    """The message to show and the original text that goes under "Detalhes"."""
    if isinstance(error, DubilantError):
        return error_message(error), safe_terminal_text(str(error))
    details = f"{type(error).__name__}: {error}"
    return UNEXPECTED_ERROR, safe_terminal_text(details)


def size_text(size: int | float | None) -> str:
    """The CLI's size with the Brazilian decimal comma."""
    return format_bytes(size).replace(".", ",")


def remaining_text(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"faltam {hours} h {minutes} min"
    if minutes:
        return f"faltam {minutes} min {seconds} s"
    return f"faltam {seconds} s"


def progress_text(progress: DownloadProgress) -> str:
    """Whatever is known: percentage, speed, sizes and remaining time."""
    parts: list[str] = []
    if progress.percentage is not None:
        parts.append(f"{int(progress.percentage)}%")
    if progress.speed_bytes_per_second is not None:
        parts.append(f"{size_text(progress.speed_bytes_per_second)}/s")
    if progress.downloaded_bytes is not None:
        if progress.total_bytes is not None:
            total = size_text(progress.total_bytes)
            parts.append(f"{size_text(progress.downloaded_bytes)} de {total}")
        else:
            parts.append(f"{size_text(progress.downloaded_bytes)} baixados")
    if progress.eta_seconds is not None:
        parts.append(remaining_text(progress.eta_seconds))
    return " · ".join(parts)


def media_values(media: MediaInfo) -> tuple[str, str, str, str, str]:
    """Title, platform, duration, author and availability, safe to display."""
    return (
        safe_terminal_text(media.title),
        safe_terminal_text(media.extractor),
        UNKNOWN_FEMALE
        if media.duration_seconds is None
        else format_duration(media.duration_seconds),
        UNKNOWN_MALE if media.uploader is None else safe_terminal_text(media.uploader),
        UNKNOWN_FEMALE if media.availability is None else safe_terminal_text(media.availability),
    )


def format_row(media_format: MediaFormat) -> tuple[str, ...]:
    """The columns of 'dubilant formats' for one format."""
    return (
        safe_terminal_text(media_format.format_id),
        safe_terminal_text(media_format.extension or "?"),
        safe_terminal_text(media_format.resolution or "?"),
        safe_terminal_text(media_format.video_codec or "?"),
        safe_terminal_text(media_format.audio_codec or "?"),
        size_text(media_format.filesize_bytes),
    )


def browser_label(browser: BrowserAvailability) -> str:
    name = safe_terminal_text(browser.identifier)
    return f"{name} {BROWSER_FOUND}" if browser.application_detected else name
