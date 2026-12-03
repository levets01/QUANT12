"""12 independent agents + registry."""

from backend.agents.arbitrage_detector import ArbitrageDetector
from backend.agents.capital_manager import CapitalManager
from backend.agents.execution_engine import ExecutionEngine
from backend.agents.fraud_detector import FraudDetector
from backend.agents.liquidity_analyzer import LiquidityAnalyzer
from backend.agents.market_scanner import MarketScanner
from backend.agents.news_intelligence import NewsIntelligence
from backend.agents.performance_auditor import PerformanceAuditor
from backend.agents.risk_manager import RiskManager
from backend.agents.sentiment_analyzer import SentimentAnalyzer
from backend.agents.strategy_engine import StrategyEngine
from backend.agents.technical_analyst import TechnicalAnalyst

AGENT_CLASSES = [
    MarketScanner, TechnicalAnalyst, ArbitrageDetector, LiquidityAnalyzer,
    SentimentAnalyzer, NewsIntelligence, FraudDetector, CapitalManager,
    RiskManager, StrategyEngine, ExecutionEngine, PerformanceAuditor,
]

__all__ = [c.__name__ for c in AGENT_CLASSES] + ["AGENT_CLASSES"]
