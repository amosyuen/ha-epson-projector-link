"""Epson ESC/VP.net 1.0 CONNECT, manual section 5.6.3."""

from .const import ESCVPNET_CONNECT_COMMAND


class AuthenticationError(ConnectionError):
    """Projector requested or rejected the Monitor password."""


def connect_packet(password: str = "") -> bytes:
    """Build the connection request without truncating credentials."""
    base = ESCVPNET_CONNECT_COMMAND.encode("ascii")
    if not password:
        return base
    if not password.isascii() or not password.isprintable() or len(password) > 16:
        raise ValueError("Monitor password must be at most 16 printable ASCII bytes")
    # One header, Password (1), Plain (1), fixed-width NUL-padded payload.
    return base[:-1] + bytes((1, 1, 1)) + password.encode("ascii").ljust(16, bytes(1))
