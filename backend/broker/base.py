"""The broker interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from backend.domain.order import Order
from backend.portfolio import Portfolio


class Broker(ABC):
    """Abstract broker: submits orders and exposes the resulting portfolio.

    Implementations must be safe to call bar-by-bar. Paper and live brokers
    share this contract so strategy/execution code is venue-agnostic.
    """

    #: True if this broker only simulates execution (no real funds at risk).
    is_paper: bool = True

    @property
    @abstractmethod
    def portfolio(self) -> Portfolio:
        """The portfolio this broker maintains."""

    @abstractmethod
    def submit(self, order: Order, price: float, *, bar_index: int | None = None) -> Order:
        """Submit *order* for execution at the given reference *price*.

        :param order: The order to execute.
        :param price: Reference (e.g. bar close) price used for fill modelling.
        :param bar_index: Optional current bar index for latency/cooldown logic.
        :return: The same order, updated with its resulting status and fills.
        """
