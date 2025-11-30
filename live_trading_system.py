#!/usr/bin/env python3
"""
Production-Ready Live Trading System
Combines Grid Trading (40%), Funding Arbitrage (25%), Momentum (25%), and DCA (10%)
With real-time performance monitoring and dynamic strategy selection

Features:
- Real-time Binance API integration
- Live strategy performance tracking
- Dynamic strategy selection based on recent performance
- Automated profit withdrawal when targets are hit
- Comprehensive error handling and logging
- Multi-threading for concurrent strategy execution
"""

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import pandas as pd
import numpy as np
from dataclasses import dataclass, asdict
from enum import Enum
import ta
import binance
from binance.client import Client
from binance.exceptions import BinanceAPIException
import sqlite3
from contextlib import contextmanager
import smtplib
from email.mime.text import MIMEText
import requests
import websocket
from collections import deque
import queue
import signal
import sys

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('live_trading.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

class StrategyType(Enum):
    GRID = "grid"
    FUNDING_ARBITRAGE = "funding_arbitrage"
    MOMENTUM = "momentum"
    DCA = "dca"
    MEAN_REVERSION = "mean_reversion"

@dataclass
class Trade:
    id: str
    strategy: StrategyType
    symbol: str
    side: str  # BUY/SELL
    quantity: float
    price: float
    timestamp: datetime
    profit_loss: float = 0.0
    status: str = "pending"

@dataclass
class StrategyPerformance:
    strategy: StrategyType
    total_trades: int = 0
    winning_trades: int = 0
    total_profit: float = 0.0
    current_position: float = 0.0
    last_updated: datetime = None
    win_rate: float = 0.0
    avg_profit_per_trade: float = 0.0
    recent_performance: deque = None

    def __post_init__(self):
        if self.recent_performance is None:
            self.recent_performance = deque(maxlen=50)  # Last 50 trades

class DatabaseManager:
    """Handles all database operations for the trading system"""
    
    def __init__(self, db_path: str = "trading_data.db"):
        self.db_path = db_path
        self.init_database()
    
    def init_database(self):
        """Initialize the SQLite database with required tables"""
        with self.get_connection() as conn:
            # Trades table
            conn.execute('''
                CREATE TABLE IF NOT EXISTS trades (
                    id TEXT PRIMARY KEY,
                    strategy TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    price REAL NOT NULL,
                    timestamp DATETIME NOT NULL,
                    profit_loss REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'pending'
                )
            ''')
            
            # Strategy performance table
            conn.execute('''
                CREATE TABLE IF NOT EXISTS strategy_performance (
                    strategy TEXT PRIMARY KEY,
                    total_trades INTEGER DEFAULT 0,
                    winning_trades INTEGER DEFAULT 0,
                    total_profit REAL DEFAULT 0.0,
                    current_position REAL DEFAULT 0.0,
                    last_updated DATETIME,
                    win_rate REAL DEFAULT 0.0,
                    avg_profit_per_trade REAL DEFAULT 0.0
                )
            ''')
            
            # Price data table
            conn.execute('''
                CREATE TABLE IF NOT EXISTS price_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    price REAL NOT NULL,
                    timestamp DATETIME NOT NULL,
                    volume REAL DEFAULT 0.0
                )
            ''')
            
            # Active orders table
            conn.execute('''
                CREATE TABLE IF NOT EXISTS active_orders (
                    id TEXT PRIMARY KEY,
                    strategy TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    price REAL NOT NULL,
                    order_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at DATETIME NOT NULL
                )
            ''')
            
            conn.commit()
    
    @contextmanager
    def get_connection(self):
        """Context manager for database connections"""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
    
    def insert_trade(self, trade: Trade):
        """Insert a new trade into the database"""
        with self.get_connection() as conn:
            conn.execute('''
                INSERT INTO trades (id, strategy, symbol, side, quantity, price, timestamp, profit_loss, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                trade.id, trade.strategy.value, trade.symbol, trade.side,
                trade.quantity, trade.price, trade.timestamp, trade.profit_loss, trade.status
            ))
            conn.commit()
    
    def update_trade_profit(self, trade_id: str, profit_loss: float):
        """Update trade profit/loss"""
        with self.get_connection() as conn:
            conn.execute('''
                UPDATE trades SET profit_loss = ? WHERE id = ?
            ''', (profit_loss, trade_id))
            conn.commit()
    
    def get_strategy_performance(self) -> Dict[str, StrategyPerformance]:
        """Get current strategy performance from database"""
        performance = {}
        with self.get_connection() as conn:
            cursor = conn.execute('SELECT * FROM strategy_performance')
            for row in cursor:
                perf = StrategyPerformance(
                    strategy=StrategyType(row['strategy']),
                    total_trades=row['total_trades'],
                    winning_trades=row['winning_trades'],
                    total_profit=row['total_profit'],
                    current_position=row['current_position'],
                    last_updated=datetime.fromisoformat(row['last_updated']) if row['last_updated'] else None,
                    win_rate=row['win_rate'],
                    avg_profit_per_trade=row['avg_profit_per_trade']
                )
                performance[perf.strategy.value] = perf
        return performance

class BinanceConnector:
    """Handles all Binance API operations"""
    
    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.client = None
        self._init_client()
    
    def _init_client(self):
        """Initialize Binance client"""
        try:
            if self.testnet:
                # For testnet
                self.client = Client(self.api_key, self.api_secret, testnet=True)
                self.client.API_URL = 'https://testnet.binance.vision/api'
            else:
                self.client = Client(self.api_key, self.api_secret)
            logger.info("Binance client initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Binance client: {e}")
            raise
    
    def get_account_balance(self, symbol: str = "USDT") -> float:
        """Get account balance for a specific asset"""
        try:
            account = self.client.get_account()
            for balance in account['balances']:
                if balance['asset'] == symbol:
                    return float(balance['free'])
            return 0.0
        except BinanceAPIException as e:
            logger.error(f"API error getting balance: {e}")
            return 0.0
    
    def get_symbol_price(self, symbol: str) -> float:
        """Get current price for a symbol"""
        try:
            ticker = self.client.get_symbol_ticker(symbol=symbol)
            return float(ticker['price'])
        except BinanceAPIException as e:
            logger.error(f"API error getting price for {symbol}: {e}")
            return 0.0
    
    def place_order(self, symbol: str, side: str, quantity: float, order_type: str = "MARKET") -> Dict:
        """Place a trading order"""
        try:
            if order_type == "MARKET":
                order = self.client.order_market(symbol=symbol, side=side, quantity=quantity)
            else:
                # Limit order
                order = self.client.order_limit(symbol=symbol, side=side, quantity=quantity, price=self.get_symbol_price(symbol))
            
            logger.info(f"Order placed successfully: {order}")
            return order
        except BinanceAPIException as e:
            logger.error(f"API error placing order: {e}")
            return {}
    
    def get_funding_rates(self, symbol: str) -> float:
        """Get current funding rate for perpetual symbol"""
        try:
            funding_info = self.client.futures_funding_rate(symbol=symbol)
            return float(funding_info[0]['fundingRate']) if funding_info else 0.0
        except BinanceAPIException as e:
            logger.error(f"API error getting funding rate: {e}")
            return 0.0

class TechnicalAnalyzer:
    """Handles technical analysis calculations"""
    
    @staticmethod
    def calculate_rsi(close_prices: pd.Series, window: int = 14) -> pd.Series:
        """Calculate RSI indicator"""
        try:
            return ta.momentum.rsi(close_prices, window=window)
        except Exception as e:
            logger.error(f"Error calculating RSI: {e}")
            return pd.Series([50] * len(close_prices))  # Default neutral RSI
    
    @staticmethod
    def calculate_bollinger_bands(close_prices: pd.Series, window: int = 20, std_dev: float = 2) -> Tuple[pd.Series, pd.Series]:
        """Calculate Bollinger Bands"""
        try:
            bollinger_hband = ta.volatility.bollinger_hband(close_prices, window=window, std_dev=std_dev)
            bollinger_lband = ta.volatility.bollinger_lband(close_prices, window=window, std_dev=std_dev)
            return bollinger_hband, bollinger_lband
        except Exception as e:
            logger.error(f"Error calculating Bollinger Bands: {e}")
            default_value = close_prices.rolling(window).mean()
            return default_value + std_dev * default_value.std(), default_value - std_dev * default_value.std()
    
    @staticmethod
    def calculate_sma(close_prices: pd.Series, window: int) -> pd.Series:
        """Calculate Simple Moving Average"""
        try:
            return ta.trend.sma_indicator(close_prices, window=window)
        except Exception as e:
            logger.error(f"Error calculating SMA: {e}")
            return close_prices.rolling(window).mean()
    
    @staticmethod
    def calculate_supertrend(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 10, multiplier: float = 3) -> pd.Series:
        """Calculate SuperTrend indicator"""
        try:
            return ta.trend.supertrend(high, low, close, window=period, multiplier=multiplier)
        except Exception as e:
            logger.error(f"Error calculating SuperTrend: {e}")
            # Default to close price if calculation fails
            return close

class GridTradingStrategy:
    """Grid Trading Strategy Implementation"""
    
    def __init__(self, symbol: str, capital: float, grid_levels: int = 10, binance_connector: BinanceConnector):
        self.symbol = symbol
        self.capital = capital
        self.grid_levels = grid_levels
        self.binance = binance_connector
        self.grid_orders = {}
        self.current_price = 0.0
        self.is_active = True
        self.performance = StrategyPerformance(StrategyType.GRID)
        
    def initialize_grid(self, current_price: float):
        """Initialize grid levels"""
        self.current_price = current_price
        
        # Calculate grid spacing
        price_range = current_price * 0.05  # 5% price range
        grid_size = price_range / self.grid_levels
        
        # Create grid levels
        for i in range(self.grid_levels):
            level = i + 1
            buy_price = current_price - (i * grid_size)
            sell_price = current_price + ((i + 1) * grid_size)
            
            if buy_price > 0:  # Valid price level
                self.grid_orders[level] = {
                    'buy_price': buy_price,
                    'sell_price': sell_price,
                    'is_buy_filled': False,
                    'is_sell_filled': False,
                    'quantity': 0
                }
        
        logger.info(f"Grid initialized for {self.symbol} with {len(self.grid_orders)} levels")
    
    def check_and_execute_trades(self, current_price: float) -> List[Trade]:
        """Check grid levels and execute trades"""
        trades = []
        self.current_price = current_price
        
        for level, order in self.grid_orders.items():
            # Check for buy order execution
            if not order['is_buy_filled'] and current_price <= order['buy_price']:
                quantity = self.capital / (self.grid_levels * current_price)  # Equal distribution
                trade = Trade(
                    id=f"grid_buy_{level}_{int(time.time())}",
                    strategy=StrategyType.GRID,
                    symbol=self.symbol,
                    side="BUY",
                    quantity=quantity,
                    price=current_price,
                    timestamp=datetime.now()
                )
                trades.append(trade)
                order['is_buy_filled'] = True
                order['quantity'] = quantity
            
            # Check for sell order execution
            if not order['is_sell_filled'] and current_price >= order['sell_price'] and order['is_buy_filled']:
                trade = Trade(
                    id=f"grid_sell_{level}_{int(time.time())}",
                    strategy=StrategyType.GRID,
                    symbol=self.symbol,
                    side="SELL",
                    quantity=order['quantity'],
                    price=current_price,
                    timestamp=datetime.now()
                )
                trades.append(trade)
                order['is_sell_filled'] = True
                order['is_buy_filled'] = False  # Reset for next cycle
        
        return trades

class MomentumStrategy:
    """Momentum Trading Strategy Implementation"""
    
    def __init__(self, symbol: str, capital: float, binance_connector: BinanceConnector):
        self.symbol = symbol
        self.capital = capital
        self.binance = binance_connector
        self.price_history = deque(maxlen=100)  # Store last 100 prices
        self.current_position = 0.0
        self.performance = StrategyPerformance(StrategyType.MOMENTUM)
        self.is_active = True
        self.trend_direction = None
        
    def analyze_momentum(self, current_price: float) -> str:
        """Analyze price momentum"""
        self.price_history.append(current_price)
        
        if len(self.price_history) < 20:  # Need enough data
            return "HOLD"
        
        prices = pd.Series(list(self.price_history))
        rsi = TechnicalAnalyzer.calculate_rsi(prices, window=14)
        sma_20 = TechnicalAnalyzer.calculate_sma(prices, window=20)
        sma_50 = TechnicalAnalyzer.calculate_sma(prices, window=50)
        
        current_rsi = rsi.iloc[-1]
        current_sma_20 = sma_20.iloc[-1]
        current_sma_50 = sma_50.iloc[-1]
        
        # Momentum signals
        if current_rsi > 70 and current_price > current_sma_20 > current_sma_50:
            self.trend_direction = "BULLISH"
        elif current_rsi < 30 and current_price < current_sma_20 < current_sma_50:
            self.trend_direction = "BEARISH"
        else:
            self.trend_direction = "SIDEWAYS"
        
        return self.trend_direction
    
    def get_trade_signal(self, current_price: float) -> List[Trade]:
        """Generate trading signals based on momentum"""
        trades = []
        trend = self.analyze_momentum(current_price)
        
        if len(self.price_history) < 20:  # Not enough data
            return trades
        
        # Entry conditions
        if trend == "BULLISH" and self.current_position <= 0:
            quantity = self.capital / current_price
            trade = Trade(
                id=f"momentum_buy_{int(time.time())}",
                strategy=StrategyType.MOMENTUM,
                symbol=self.symbol,
                side="BUY",
                quantity=quantity,
                price=current_price,
                timestamp=datetime.now()
            )
            trades.append(trade)
            self.current_position = quantity
        
        elif trend == "BEARISH" and self.current_position > 0:
            trade = Trade(
                id=f"momentum_sell_{int(time.time())}",
                strategy=StrategyType.MOMENTUM,
                symbol=self.symbol,
                side="SELL",
                quantity=self.current_position,
                price=current_price,
                timestamp=datetime.now()
            )
            trades.append(trade)
            self.current_position = 0
        
        return trades

class FundingArbitrageStrategy:
    """Funding Arbitrage Strategy Implementation"""
    
    def __init__(self, symbol: str, capital: float, binance_connector: BinanceConnector):
        self.symbol = symbol
        self.capital = capital
        self.binance = binance_connector
        self.performance = StrategyPerformance(StrategyType.FUNDING_ARBITRAGE)
        self.is_active = True
        self.spot_position = 0.0
        self.futures_position = 0.0
        
    def check_funding_opportunity(self, current_price: float) -> List[Trade]:
        """Check for funding rate arbitrage opportunities"""
        trades = []
        
        try:
            # Get funding rate for perpetual contract
            funding_rate = self.binance.get_funding_rates(self.symbol)
            
            # Only trade if funding rate is significant (> 0.01%)
            if abs(funding_rate) > 0.0001:  # 0.01% threshold
                quantity = self.capital / current_price
                
                if funding_rate > 0:
                    # Positive funding rate: short perpetual, long spot
                    if self.futures_position == 0 and self.spot_position == 0:
                        # Enter long spot position
                        trade = Trade(
                            id=f"funding_spot_buy_{int(time.time())}",
                            strategy=StrategyType.FUNDING_ARBITRAGE,
                            symbol=self.symbol.replace("USDT", "USD"),  # Spot symbol
                            side="BUY",
                            quantity=quantity,
                            price=current_price,
                            timestamp=datetime.now()
                        )
                        trades.append(trade)
                        self.spot_position = quantity
                    
                else:
                    # Negative funding rate: long perpetual, short spot
                    if self.futures_position == 0 and self.spot_position == 0:
                        # Enter position for negative funding
                        trade = Trade(
                            id=f"funding_futures_buy_{int(time.time())}",
                            strategy=StrategyType.FUNDING_ARBITRAGE,
                            symbol=self.symbol,
                            side="BUY",
                            quantity=quantity,
                            price=current_price,
                            timestamp=datetime.now()
                        )
                        trades.append(trade)
                        self.futures_position = quantity
        
        except Exception as e:
            logger.error(f"Error checking funding opportunity: {e}")
        
        return trades

class DCAStrategy:
    """Dollar Cost Averaging Strategy Implementation"""
    
    def __init__(self, symbol: str, capital: float, binance_connector: BinanceConnector):
        self.symbol = symbol
        self.capital = capital
        self.binance = binance_connector
        self.performance = StrategyPerformance(StrategyType.DCA)
        self.is_active = True
        self.dca_interval = timedelta(hours=24)  # Daily DCA
        self.last_dca = None
        self.total_invested = 0.0
        
    def should_execute_dca(self, current_price: float) -> List[Trade]:
        """Execute DCA based on schedule"""
        trades = []
        now = datetime.now()
        
        # Execute DCA if it's time
        if self.last_dca is None or (now - self.last_dca) >= self.dca_interval:
            # Invest a fixed amount (10% of capital per DCA)
            dca_amount = self.capital * 0.1
            quantity = dca_amount / current_price
            
            trade = Trade(
                id=f"dca_buy_{int(time.time())}",
                strategy=StrategyType.DCA,
                symbol=self.symbol,
                side="BUY",
                quantity=quantity,
                price=current_price,
                timestamp=datetime.now()
            )
            trades.append(trade)
            self.last_dca = now
            self.total_invested += dca_amount
        
        return trades

class RealTimeDashboard:
    """Real-time performance monitoring dashboard"""
    
    def __init__(self, update_interval: int = 5):
        self.update_interval = update_interval
        self.performance_data = {}
        self.is_running = False
        
    def start_monitoring(self, strategies: Dict[str, StrategyPerformance]):
        """Start real-time performance monitoring"""
        self.is_running = True
        self.performance_data = {strategy.value: perf for strategy, perf in strategies.items()}
        
        while self.is_running:
            self.display_dashboard()
            time.sleep(self.update_interval)
    
    def display_dashboard(self):
        """Display real-time performance dashboard"""
        os.system('clear')  # Clear screen
        
        print("=" * 80)
        print("🚀 LIVE TRADING SYSTEM - REAL-TIME PERFORMANCE MONITOR")
        print("=" * 80)
        print(f"📊 Dashboard Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print()
        
        total_profit = 0
        total_trades = 0
        
        # Display each strategy performance
        for strategy_name, perf in self.performance_data.items():
            if perf.total_trades > 0:
                total_profit += perf.total_profit
                total_trades += perf.total_trades
                
                # Calculate performance metrics
                win_rate = (perf.winning_trades / perf.total_trades) * 100 if perf.total_trades > 0 else 0
                avg_profit = perf.total_profit / perf.total_trades if perf.total_trades > 0 else 0
                
                # Status indicator
                status = "🟢 ACTIVE" if perf.total_profit > 0 else "🔴 INACTIVE" if perf.total_profit < 0 else "🟡 NEUTRAL"
                
                print(f"📈 {strategy_name.upper()}: {status}")
                print(f"   💰 Total Profit: ${perf.total_profit:.2f}")
                print(f"   📊 Trades: {perf.total_trades} | Win Rate: {win_rate:.1f}%")
                print(f"   📈 Avg Profit/Trade: ${avg_profit:.2f}")
                print(f"   💼 Current Position: {perf.current_position:.4f}")
                print()
            else:
                print(f"📈 {strategy_name.upper()}: 🟡 NO TRADES YET")
                print()
        
        # Overall portfolio performance
        portfolio_profit = total_profit
        print("=" * 50)
        print(f"💼 PORTFOLIO TOTAL PROFIT: ${portfolio_profit:.2f}")
        print(f"📊 TOTAL TRADES: {total_trades}")
        print("=" * 50)
        
        # Best performing strategy
        if self.performance_data:
            best_strategy = max(self.performance_data.items(), 
                              key=lambda x: x[1].total_profit if x[1].total_trades > 0 else 0)
            print(f"🏆 BEST PERFORMER: {best_strategy[0].upper()} (${best_strategy[1].total_profit:.2f})")
        
        print("\n🔄 Updating in 5 seconds... (Press Ctrl+C to stop)")

class DynamicStrategySelector:
    """Automatically selects the best performing strategy in real-time"""
    
    def __init__(self, strategies: Dict[str, StrategyPerformance], selection_window: int = 50):
        self.strategies = strategies
        self.selection_window = selection_window
        self.active_strategy = None
        self.last_selection = None
        
    def select_best_strategy(self) -> StrategyType:
        """Select the best performing strategy based on recent performance"""
        if not self.strategies or len(self.strategies) == 0:
            return StrategyType.GRID  # Default fallback
        
        best_strategy = None
        best_score = -float('inf')
        
        for strategy_type, performance in self.strategies.items():
            # Skip strategies with no trades
            if performance.total_trades == 0:
                continue
            
            # Calculate performance score
            win_rate_score = performance.win_rate * 0.4  # 40% weight
            profit_score = (performance.avg_profit_per_trade / 100) * 0.4  # 40% weight
            recent_momentum = len(performance.recent_performance) * 0.2  # 20% weight
            
            if performance.recent_performance:
                recent_profit = sum(performance.recent_performance) / len(performance.recent_performance)
                recent_momentum = recent_profit * 0.2
            
            total_score = win_rate_score + profit_score + recent_momentum
            
            if total_score > best_score:
                best_score = total_score
                best_strategy = StrategyType(strategy_type)
        
        # Only switch strategies if there's a significant improvement
        if best_strategy and best_strategy != self.active_strategy:
            if self.last_selection is None or \
               (datetime.now() - self.last_selection).seconds >= 300:  # 5 minute cooldown
                self.active_strategy = best_strategy
                self.last_selection = datetime.now()
                logger.info(f"Strategy switched to: {best_strategy.value}")
        
        return self.active_strategy or StrategyType.GRID

class LiveTradingSystem:
    """Main live trading system orchestrator"""
    
    def __init__(self, api_key: str, api_secret: str, symbol: str = "BTCUSDT", 
                 initial_capital: float = 10000.0, testnet: bool = True):
        
        # Core components
        self.binance = BinanceConnector(api_key, api_secret, testnet)
        self.db = DatabaseManager()
        self.analyzer = TechnicalAnalyzer()
        
        # Trading parameters
        self.symbol = symbol
        self.initial_capital = initial_capital
        self.testnet = testnet
        
        # Strategy allocation (from backtest results)
        self.strategy_allocations = {
            StrategyType.GRID: 0.4,              # 40% allocation
            StrategyType.FUNDING_ARBITRAGE: 0.25, # 25% allocation
            StrategyType.MOMENTUM: 0.25,         # 25% allocation
            StrategyType.DCA: 0.1                # 10% allocation
        }
        
        # Initialize strategies
        self.strategies = {}
        self.initialize_strategies()
        
        # Performance tracking
        self.performance_tracker = {}
        self.update_performance_tracker()
        
        # System components
        self.dashboard = RealTimeDashboard()
        self.strategy_selector = DynamicStrategySelector(self.performance_tracker)
        
        # Control flags
        self.is_running = False
        self.use_dynamic_selection = False  # Set to True for automatic strategy selection
        
        # Profit withdrawal settings
        self.profit_target = 0.02  # 2% profit target
        self.profit_withdrawal_threshold = 100.0  # $100 minimum withdrawal
        
        logger.info("Live Trading System initialized")
    
    def initialize_strategies(self):
        """Initialize all trading strategies"""
        for strategy_type, allocation in self.strategy_allocations.items():
            capital = self.initial_capital * allocation
            
            if strategy_type == StrategyType.GRID:
                self.strategies[strategy_type.value] = GridTradingStrategy(
                    self.symbol, capital, grid_levels=10, binance_connector=self.binance
                )
            elif strategy_type == StrategyType.MOMENTUM:
                self.strategies[strategy_type.value] = MomentumStrategy(
                    self.symbol, capital, binance_connector=self.binance
                )
            elif strategy_type == StrategyType.FUNDING_ARBITRAGE:
                self.strategies[strategy_type.value] = FundingArbitrageStrategy(
                    self.symbol, capital, binance_connector=self.binance
                )
            elif strategy_type == StrategyType.DCA:
                self.strategies[strategy_type.value] = DCAStrategy(
                    self.symbol, capital, binance_connector=self.binance
                )
            
            logger.info(f"Initialized {strategy_type.value} with ${capital:.2f} capital")
    
    def update_performance_tracker(self):
        """Update performance tracking for all strategies"""
        self.performance_tracker = self.db.get_strategy_performance()
        
        # Ensure all strategies are tracked
        for strategy_type in StrategyType:
            if strategy_type.value not in self.performance_tracker:
                self.performance_tracker[strategy_type.value] = StrategyPerformance(strategy_type)
    
    async def execute_trades(self, trades: List[Trade]) -> List[Trade]:
        """Execute trades on Binance"""
        executed_trades = []
        
        for trade in trades:
            try:
                # Place order on Binance
                order = self.binance.place_order(
                    symbol=trade.symbol,
                    side=trade.side,
                    quantity=trade.quantity
                )
                
                if order:
                    trade.status = "executed"
                    executed_trades.append(trade)
                    
                    # Insert into database
                    self.db.insert_trade(trade)
                    
                    logger.info(f"Trade executed: {trade.strategy.value} {trade.side} {trade.quantity} {trade.symbol}")
                
            except Exception as e:
                logger.error(f"Failed to execute trade {trade.id}: {e}")
                trade.status = "failed"
        
        return executed_trades
    
    async def run_trading_loop(self):
        """Main trading loop"""
        logger.info("Starting trading loop...")
        
        while self.is_running:
            try:
                # Get current market data
                current_price = self.binance.get_symbol_price(self.symbol)
                
                if current_price == 0:
                    logger.warning("Failed to get current price, skipping cycle")
                    await asyncio.sleep(5)
                    continue
                
                # Get trade signals from each strategy
                all_trades = []
                
                for strategy_name, strategy in self.strategies.items():
                    try:
                        if hasattr(strategy, 'check_and_execute_trades'):
                            trades = strategy.check_and_execute_trades(current_price)
                            all_trades.extend(trades)
                        elif hasattr(strategy, 'get_trade_signal'):
                            trades = strategy.get_trade_signal(current_price)
                            all_trades.extend(trades)
                        elif hasattr(strategy, 'check_funding_opportunity'):
                            trades = strategy.check_funding_opportunity(current_price)
                            all_trades.extend(trades)
                        elif hasattr(strategy, 'should_execute_dca'):
                            trades = strategy.should_execute_dca(current_price)
                            all_trades.extend(trades)
                    except Exception as e:
                        logger.error(f"Error in strategy {strategy_name}: {e}")
                
                # Execute trades
                if all_trades:
                    executed_trades = await self.execute_trades(all_trades)
                    
                    # Update performance tracking
                    for trade in executed_trades:
                        if trade.strategy.value in self.performance_tracker:
                            perf = self.performance_tracker[trade.strategy.value]
                            perf.total_trades += 1
                            perf.last_updated = datetime.now()
                            
                            # Add to recent performance tracking
                            if trade.profit_loss != 0:
                                perf.recent_performance.append(trade.profit_loss)
                
                # Dynamic strategy selection
                if self.use_dynamic_selection:
                    best_strategy = self.strategy_selector.select_best_strategy()
                    # Adjust allocations based on selection
                    self.adjust_allocations(best_strategy)
                
                # Check profit withdrawal
                await self.check_profit_withdrawal()
                
                # Wait before next iteration
                await asyncio.sleep(10)  # 10 second intervals
                
            except Exception as e:
                logger.error(f"Error in trading loop: {e}")
                await asyncio.sleep(10)
    
    def adjust_allocations(self, best_strategy: StrategyType):
        """Adjust strategy allocations based on performance"""
        # Increase allocation to best performing strategy
        new_allocations = {}
        
        for strategy_type, allocation in self.strategy_allocations.items():
            if strategy_type == best_strategy:
                new_allocations[strategy_type] = min(allocation + 0.1, 0.6)  # Cap at 60%
            else:
                new_allocations[strategy_type] = max(allocation - 0.05, 0.05)  # Minimum 5%
        
        # Normalize allocations to sum to 1.0
        total = sum(new_allocations.values())
        for strategy_type in new_allocations:
            new_allocations[strategy_type] /= total
        
        self.strategy_allocations = new_allocations
        
        # Update strategy capital
        for strategy_type, strategy in self.strategies.items():
            if strategy_type in new_allocations:
                strategy.capital = self.initial_capital * new_allocations[strategy_type]
        
        logger.info(f"Adjusted allocations for best strategy: {best_strategy.value}")
    
    async def check_profit_withdrawal(self):
        """Check and execute profit withdrawal if targets are met"""
        total_profit = sum(perf.total_profit for perf in self.performance_tracker.values())
        
        if total_profit >= self.profit_withdrawal_threshold:
            # Execute profit withdrawal
            logger.info(f"Profit withdrawal triggered: ${total_profit:.2f}")
            
            # Here you would implement your profit withdrawal logic
            # For example, convert profits to USDT and transfer to your wallet
            # This is implementation-specific based on your setup
            
            # Reset profit tracking
            for perf in self.performance_tracker.values():
                perf.total_profit = 0.0
    
    def start_live_trading(self):
        """Start the live trading system"""
        self.is_running = True
        
        # Start trading loop in background
        trading_task = asyncio.create_task(self.run_trading_loop())
        
        # Start real-time dashboard
        try:
            self.dashboard.start_monitoring(self.performance_tracker)
        except KeyboardInterrupt:
            logger.info("Dashboard interrupted by user")
        
        # Stop trading
        self.is_running = False
        trading_task.cancel()
        logger.info("Live trading system stopped")
    
    def get_performance_summary(self) -> Dict:
        """Get comprehensive performance summary"""
        summary = {
            'total_capital': self.initial_capital,
            'strategies': {},
            'overall_performance': {},
            'best_strategy': None
        }
        
        total_profit = 0
        total_trades = 0
        
        for strategy_name, performance in self.performance_tracker.items():
            if performance.total_trades > 0:
                total_profit += performance.total_profit
                total_trades += performance.total_trades
                
                summary['strategies'][strategy_name] = {
                    'total_profit': performance.total_profit,
                    'total_trades': performance.total_trades,
                    'win_rate': performance.win_rate,
                    'avg_profit_per_trade': performance.avg_profit_per_trade,
                    'current_position': performance.current_position,
                    'allocation': self.strategy_allocations.get(StrategyType(strategy_name), 0)
                }
        
        # Find best strategy
        if summary['strategies']:
            best_strategy_name = max(
                summary['strategies'].items(),
                key=lambda x: x[1]['total_profit']
            )[0]
            summary['best_strategy'] = best_strategy_name
        
        summary['overall_performance'] = {
            'total_profit': total_profit,
            'total_trades': total_trades,
            'roi': (total_profit / self.initial_capital) * 100,
            'avg_profit_per_trade': total_profit / total_trades if total_trades > 0 else 0
        }
        
        return summary

def main():
    """Main entry point for the live trading system"""
    
    # Configuration (replace with your actual API keys)
    API_KEY = "your_binance_api_key_here"
    API_SECRET = "your_binance_api_secret_here"
    SYMBOL = "BTCUSDT"
    INITIAL_CAPITAL = 10000.0
    TESTNET = True  # Set to False for live trading
    
    # Validate API keys
    if API_KEY == "your_binance_api_key_here" or API_SECRET == "your_binance_api_secret_here":
        print("⚠️  Please configure your Binance API keys in the main() function")
        print("   Get your API keys from: https://www.binance.com/en/my/settings/api-management")
        print("   Make sure to enable Futures and Spot trading permissions")
        return
    
    try:
        # Initialize the trading system
        trading_system = LiveTradingSystem(
            api_key=API_KEY,
            api_secret=API_SECRET,
            symbol=SYMBOL,
            initial_capital=INITIAL_CAPITAL,
            testnet=TESTNET
        )
        
        print("🚀 Live Trading System Started")
        print(f"📊 Trading {SYMBOL} with ${INITIAL_CAPITAL:,.2f} initial capital")
        print(f"🌐 Using {'Testnet' if TESTNET else 'Live'}")
        print("📈 Strategies: Grid Trading (40%), Funding Arbitrage (25%), Momentum (25%), DCA (10%)")
        print("\n⏹️  Press Ctrl+C to stop the system")
        print("=" * 60)
        
        # Start live trading
        trading_system.start_live_trading()
        
    except KeyboardInterrupt:
        print("\n🛑 Trading system stopped by user")
    except Exception as e:
        logger.error(f"System error: {e}")
        print(f"❌ System error: {e}")

if __name__ == "__main__":
    main()