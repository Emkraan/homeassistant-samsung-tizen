"""Errors raised by the Tizen TV client."""

from __future__ import annotations


class TizenError(Exception):
    """Base class for every error this client raises."""


class TizenConnectionError(TizenError):
    """The TV did not answer: off, in standby, or the network is down."""


class TizenAuthError(TizenError):
    """The TV rejected the pairing token or the user denied the prompt."""


class TizenPairingTimeout(TizenError):
    """Nobody accepted the pairing prompt on the TV in time."""


class TizenResponseError(TizenError):
    """The TV answered with something this client does not understand."""
