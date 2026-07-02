"""Risk engine: position sizing and pre-trade risk checks.

Every order must pass :meth:`~backend.risk.engine.RiskEngine.check_order` before
it can be submitted (STEP 9 of the plan). The engine is deterministic and takes
all inputs explicitly (portfolio, prices, timestamps), so it is fully testable.
"""

from backend.risk.config import RiskLimits
from backend.risk.engine import RiskDecision, RiskEngine

__all__ = ["RiskLimits", "RiskEngine", "RiskDecision"]
