"""Broker abstraction: a common interface for paper and (future) live venues.

The :class:`~backend.broker.base.Broker` interface lets the rest of the platform
submit orders without knowing whether they are simulated or routed to a real
exchange. The default and only concrete implementation here is the paper broker
(:mod:`backend.paper_trading`); live brokers wrap the legacy ``outputs/trader_*``
in a later phase. Per the project's constraint, PAPER is the default mode and
live trading must be explicitly configured.
"""

from backend.broker.base import Broker

__all__ = ["Broker"]
