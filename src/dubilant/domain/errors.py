"""Domain and application errors safe to present to users."""


class DubilantError(Exception):
    """Base class for expected application errors."""


class InvalidMediaUrl(DubilantError):
    """The supplied media URL is malformed."""


class UnsupportedPlatform(DubilantError):
    """The URL does not belong to an initially supported platform."""


class InvalidDownloadOptions(DubilantError):
    """The requested quality or output format is invalid."""


class InvalidBrowserConfiguration(DubilantError):
    """The requested browser cookie source is invalid or unsupported."""


class MediaUnavailable(DubilantError):
    """Metadata could not be retrieved for the requested media."""


class AuthenticationRequired(DubilantError):
    """The media requires authentication that yt-dlp could not provide."""


class FormatUnavailable(DubilantError):
    """The requested format or resolution is not available."""


class DownloadFailed(DubilantError):
    """The media download failed."""


class MissingDependency(DubilantError):
    """A runtime dependency or external executable required by an operation is missing."""


class OutputDirectoryError(DubilantError):
    """The output directory cannot be prepared or written to."""


class OutputAlreadyExists(DubilantError):
    """The resulting output file already exists."""


class DownloadCancelled(DubilantError):
    """The user cancelled the download."""
