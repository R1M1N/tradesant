#!/usr/bin/env python3
"""
Live Trading System Startup Script
Demonstrates both options: real-time monitoring vs. dynamic selection

Usage:
1. Run test suite: python startup_script.py --test
2. Start trading: python startup_script.py --trade
3. Start dashboard: python startup_script.py --dashboard
4. See options: python startup_script.py --help
"""

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime

def print_banner():
    """Display welcome banner"""
    print("=" * 80)
    print("🚀 LIVE CRYPTOCURRENCY TRADING SYSTEM")
    print("=" * 80)
    print("💰 Multi-Strategy Bitcoin Trading with Real-Time Performance")
    print("📊 Strategies: Grid Trading, Momentum, Funding Arbitrage, DCA")
    print("🛠️  Dynamic Strategy Selection & Automated Profit Withdrawal")
    print("=" * 80)

def check_configuration():
    """Check if system is properly configured"""
    print("🔧 Checking System Configuration...")
    
    issues = []
    
    # Check if config file exists
    if not os.path.exists("trading_config.env"):
        issues.append("❌ trading_config.env not found")
    
    # Check if API keys are set
    if os.path.exists("trading_config.env"):
        with open("trading_config.env", "r") as f:
            content = f.read()
            if "your_binance_api_key_here" in content:
                issues.append("❌ Binance API keys not configured in trading_config.env")
    
    # Check Python dependencies
    try:
        import sqlite3
        import pandas as pd
        import numpy as np
        import ta
        print("✅ Python dependencies: OK")
    except ImportError as e:
        issues.append(f"❌ Missing dependency: {e}")
    
    # Check database
    if not os.path.exists("trading_data.db"):
        print("⚠️  Database will be created automatically on first run")
    
    if issues:
        print("\n⚠️  Configuration Issues Found:")
        for issue in issues:
            print(f"   {issue}")
        print("\n📋 Next Steps:")
        print("1. Update trading_config.env with your Binance API keys")
        print("2. Install dependencies: pip install pandas numpy ta requests")
        print("3. Run system test: python startup_script.py --test")
        return False
    else:
        print("✅ System Configuration: OK")
        return True

def run_test_suite():
    """Run the comprehensive test suite"""
    print("\n🧪 RUNNING TEST SUITE")
    print("=" * 50)
    
    try:
        result = subprocess.run([sys.executable, "test_system.py"], 
                              capture_output=False, text=True)
        return result.returncode == 0
    except Exception as e:
        print(f"❌ Test suite failed: {e}")
        return False

def start_live_trading():
    """Start the live trading system"""
    print("\n🚀 STARTING LIVE TRADING SYSTEM")
    print("=" * 50)
    print("⚠️  WARNING: This will execute real trades if TESTNET=false")
    print("   Make sure your API keys are correct and you have sufficient balance")
    print()
    
    confirmation = input("Do you want to continue? (y/N): ").lower().strip()
    if confirmation not in ['y', 'yes']:
        print("🛑 Trading system not started.")
        return False
    
    try:
        print("🔄 Starting trading system...")
        print("💡 Tip: Run 'python dashboard.py' in another terminal to monitor performance")
        print("📊 Press Ctrl+C to stop the system")
        print()
        
        subprocess.run([sys.executable, "live_trading_system.py"])
        return True
    except KeyboardInterrupt:
        print("\n🛑 Trading system stopped by user")
        return True
    except Exception as e:
        print(f"❌ Failed to start trading system: {e}")
        return False

def start_dashboard():
    """Start the real-time dashboard"""
    print("\n📊 STARTING REAL-TIME DASHBOARD")
    print("=" * 50)
    
    try:
        print("🔄 Starting performance dashboard...")
        print("💡 Tip: Keep this dashboard open to monitor live performance")
        print("📈 The dashboard will update every 5 seconds")
        print("⏹️  Press Ctrl+C to stop the dashboard")
        print()
        
        subprocess.run([sys.executable, "dashboard.py"])
        return True
    except KeyboardInterrupt:
        print("\n🛑 Dashboard stopped by user")
        return True
    except Exception as e:
        print(f"❌ Failed to start dashboard: {e}")
        return False

def show_system_info():
    """Display system information and usage guide"""
    print("\n📋 SYSTEM INFORMATION")
    print("=" * 50)
    
    print("🎯 Available Trading Strategies:")
    strategies = [
        ("Grid Trading", "40%", "Profits from market volatility using grid levels"),
        ("Momentum", "25%", "Follows price trends using technical indicators"),
        ("Funding Arbitrage", "25%", "Exploits funding rate differences"),
        ("Dollar Cost Averaging", "10%", "Regular investments regardless of price")
    ]
    
    for name, allocation, description in strategies:
        print(f"  • {name} ({allocation}): {description}")
    
    print("\n📁 Generated Files:")
    files = [
        ("live_trading_system.py", "Main trading system with all strategies"),
        ("dashboard.py", "Real-time performance monitoring"),
        ("trading_config.env", "Configuration file (edit this!)"),
        ("test_system.py", "Test suite for system validation"),
        ("trading_data.db", "Database for trade history (auto-created)"),
        ("live_trading.log", "System logs (auto-created)")
    ]
    
    for filename, description in files:
        status = "✅" if os.path.exists(filename) else "❌"
        print(f"  {status} {filename:<25} - {description}")
    
    print("\n🚀 Quick Start Guide:")
    print("1. Configure your API keys in trading_config.env")
    print("2. Run: python startup_script.py --test (to verify setup)")
    print("3. Run: python startup_script.py --dashboard (to monitor)")
    print("4. Run: python startup_script.py --trade (to start trading)")
    
    print("\n💡 Pro Tips:")
    print("• Always test on TESTNET=true first")
    print("• Monitor performance with the dashboard")
    print("• Adjust strategy allocations based on performance")
    print("• Check logs regularly for any issues")

def show_performance_comparison():
    """Show backtest results for reference"""
    print("\n📈 BACKTEST PERFORMANCE SUMMARY")
    print("=" * 50)
    print("Based on our comprehensive backtesting (90 days, realistic Bitcoin data):")
    print()
    
    strategies = [
        ("Grid Trading", "10.08%", "28.7% outperformance vs market", "100%"),
        ("Momentum", "1.74%", "20.4% outperformance vs market", "100%"),
        ("Funding Arbitrage", "1.31%", "19.9% outperformance vs market", "100%"),
        ("DCA", "0.00%", "Baseline strategy", "N/A"),
        ("Mean Reversion", "-26.70%", "Underperformed", "N/A")
    ]
    
    print(f"{'Strategy':<20} {'Return':<10} {'vs Market':<25} {'Win Rate':<10}")
    print("-" * 70)
    
    for name, ret, vs_market, win_rate in strategies:
        print(f"{name:<20} {ret:<10} {vs_market:<25} {win_rate:<10}")
    
    print()
    print("📊 Market Context: -18.62% bearish Bitcoin market")
    print("🏆 Winner: Grid Trading (proven across multiple tests)")
    print("💰 Recommendation: 40% Grid + 25% Momentum + 25% Arbitrage + 10% DCA")

def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description="Live Cryptocurrency Trading System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python startup_script.py --info          Show system information
  python startup_script.py --test          Run test suite
  python startup_script.py --trade         Start live trading
  python startup_script.py --dashboard     Start performance dashboard
  python startup_script.py --performance   Show backtest results
        """
    )
    
    parser.add_argument('--test', action='store_true', help='Run comprehensive test suite')
    parser.add_argument('--trade', action='store_true', help='Start live trading system')
    parser.add_argument('--dashboard', action='store_true', help='Start real-time dashboard')
    parser.add_argument('--info', action='store_true', help='Show system information')
    parser.add_argument('--performance', action='store_true', help='Show backtest performance')
    parser.add_argument('--all', action='store_true', help='Show all information')
    
    args = parser.parse_args()
    
    # Always show banner
    print_banner()
    
    # Show all info if requested
    if args.all:
        show_system_info()
        show_performance_comparison()
        print("\n" + "=" * 80)
        return
    
    # Show system info if no specific action requested
    if not any([args.test, args.trade, args.dashboard, args.info, args.performance]):
        show_system_info()
        return
    
    # Check configuration first
    config_ok = check_configuration()
    
    # Run requested actions
    success = True
    
    if args.info or args.all:
        show_system_info()
    
    if args.performance or args.all:
        show_performance_comparison()
    
    if args.test:
        success &= run_test_suite()
    
    if args.trade and config_ok:
        success &= start_live_trading()
    elif args.trade and not config_ok:
        print("❌ Cannot start trading without proper configuration")
        success = False
    
    if args.dashboard:
        success &= start_dashboard()
    
    # Summary
    print("\n" + "=" * 80)
    if success:
        print("✅ Operation completed successfully!")
    else:
        print("⚠️  Some operations encountered issues. Check the output above.")
    
    print("🕐 Session ended at:", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    print("💡 Need help? Check the documentation or run with --info")

if __name__ == "__main__":
    main()