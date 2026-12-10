"""Domain and application errors safe to present to users."""


class DubilantError(Exception):
    """Base class for expected application errors."""


class InvalidMediaUrl(DubilantError):
    """The supplied media URL is malformed."""


class UnsupportedPlatform(DubilantError):
    """The URL does not belong to an initially supported platform."""


class InvalidDownloadOptions(DubilantError):
    """The requested quality or output format is invalid."""


class MediaUnavailable(DubilantError):
    """Metadata could not be retrieved for the requested media."""


class AuthenticationRequired(DubilantError):
    """The media requires authentication, which this release does not provide."""


class FormatUnavailable(DubilantError):
    """The requested format or resolution is not available."""


class DownloadFailed(DubilantError):
    """The media download failed."""


class MissingDependency(DubilantError):
    """An external executable required by an operation is missing."""


class OutputDirectoryError(DubilantError):
    """The output directory cannot be prepared or written to."""


class OutputAlreadyExists(DubilantError):
    """The resulting output file already exists."""
