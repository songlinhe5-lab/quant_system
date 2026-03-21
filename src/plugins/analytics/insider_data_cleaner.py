import logging
from typing import Dict, Any, List

logger = logging.getLogger("InsiderCleaner")

class InsiderTradingCleaner:
    """
    🚨 法证级别 SEC Form 4 数据清洗引擎 (Forensic Form 4 Sanitizer)
    专治各种“期权行权当买入”、“高管套现被无视”的数据幻觉。
    """
    
    @staticmethod
    def parse_and_clean(raw_transactions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        接收从 yfinance 或 SEC API 抓取的原始内部人交易列表，输出绝对真实的资金净流向。
        """
        if not raw_transactions:
            return {"insider_signal": "NEUTRAL", "net_insider_flow": 0.0}

        total_buy_value = 0.0
        total_sell_value = 0.0
        buy_count = 0
        sell_count = 0

        for txn in raw_transactions:
            # 兼容不同数据源的字段命名 (yfinance, FMP, SEC EDGAR)
            txn_code = str(txn.get('transactionCode', txn.get('Transaction', ''))).upper()
            txn_text = str(txn.get('transactionText', txn.get('Text', ''))).upper()
            
            # 安全提取金额与股数
            try:
                value = float(txn.get('value', txn.get('Value', 0.0)))
                shares = float(txn.get('shares', txn.get('Shares', 0.0)))
            except (ValueError, TypeError):
                continue

            # ========================================================
            # 🚨 致命漏洞修复 1：物理拦截衍生品行权与股权激励 (Code M / A)
            # ========================================================
            if 'EXERCISE' in txn_text or 'OPTION' in txn_text or 'AWARD' in txn_text or 'GRANT' in txn_text or txn_code in ['M', 'A']:
                logger.debug(f"🛡️ [清洗拦截] 剔除期权行权/激励记录: {shares}股 (非真实二级市场买入)")
                continue # 直接跳过，绝对不允许其金额污染买入资金池！

            # ========================================================
            # 🚨 致命漏洞修复 2：精准捕获公开市场抛售 (Code S)
            # ========================================================
            if 'SALE' in txn_text or 'SELL' in txn_text or txn_code == 'S':
                total_sell_value += value
                sell_count += 1
                continue

            # ========================================================
            # 🚨 致命漏洞修复 3：精准认定真实的公开市场买入 (Code P)
            # ========================================================
            if 'PURCHASE' in txn_text or 'BUY' in txn_text or txn_code == 'P':
                total_buy_value += value
                buy_count += 1
                continue

        # ========================================================
        # 🧠 核心重构：净头寸核算 (Net Insider Flow)
        # ========================================================
        # 真实的内部人态度 = 真金白银买入 - 真金白银卖出
        net_flow = total_buy_value - total_sell_value

        # 信号生成逻辑 (带有金额防噪阈值，例如净流入必须大于 10 万美元才算利好)
        signal = "NEUTRAL"
        if net_flow > 100000 and buy_count > 0:
            signal = "ACCUMULATION (真实净买入)"
        elif net_flow < -100000 and sell_count > 0:
            signal = "DISTRIBUTION (高管净抛售)"

        # 整理战报
        cleaned_data = {
            "total_buy_value_usd": round(total_buy_value, 2),
            "total_sell_value_usd": round(total_sell_value, 2),
            "net_insider_flow_usd": round(net_flow, 2),
            "buy_count": buy_count,
            "sell_count": sell_count,
            "insider_signal": signal
        }
        
        logger.info(f"📊 [内部人透视] 净流向: ${net_flow:,.2f} | 判定: {signal} | (真买入: {buy_count}笔, 真抛售: {sell_count}笔)")
        
        return cleaned_data