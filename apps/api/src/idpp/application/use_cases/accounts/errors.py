"""Typed errors raised by account administration use cases."""

from __future__ import annotations


class AdministratorPasswordRequired(Exception):
    """Administrator accounts must be created with an explicit password."""
