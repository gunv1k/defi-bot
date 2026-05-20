import os
import asyncio
import requests
import threading
from flask import Flask
from telegram import Bot
from datetime import datetime

# ========== НАСТРОЙКИ ==========
TELEGRAM_TOKEN = os.environ.get("8707265465:AAHLgrRUPgJbTjQ-FNudiRLBssOvfCJFh5s")
CHAT_ID = os.environ.get("5201365050")

USDC = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"

TOKENS = {
    "WETH": "0x7ceB23fD6bC0adD59E62ac25578270cFf1b9f619",
    "WBTC": "0x1bfd67037b42cf73acF2047067bd4F2C47D9BfD6",
    "MATIC": "0x0000000000000000000000000000000000001010",
    "PEPE": "0x263534a4Fe3cb249dF46810718B7B612a30ebbff",
    "SHIB": "0x6f8a06447Ff6FcF75d17eB34bFD2d74C7EFcD506",
    "DOGE": "0xb7ddc6414bf4f5515b52d8b1c6394c1e44ac0e0e",
    "FLOKI": "0xCfB24d3C3767364391340a2E6d99c64F1Cbd7A3D",
    "BONK": "0x0f7F5b2D6a8b8788F61D2D5f8Ec5C81A2F6C9e8D",
    "QUICK": "0x831753DD7087CaC61aB5644b308642cc1c33Dc13",
    "CRV": "0x172370d5Cd63279eFa6d502DAB29171933a610AF",
    "AAVE": "0xD6DF932A45C0f255f85145f286eA0b292B21C90B",
    "LINK": "0x53E0bca35eC356BD5ddDFebbD1Fc0fD03FaBad39",
    "USDT": "0xc2132D05D31c914a87C6611C10748AEb04B58e8F",
    "DAI": "0x8f3Cf7ad23Cd3CaDbD9735AFf958023239c6A063",
    "UNI": "0xb33EaAd8d922B1083446DC23f610c2567b5180f0",
}

AMOUNT_USDC = 100
MIN_PROFIT = 1.8
CHECK_INTERVAL = 3

# Flask-приложение для health-check
flask_app = Flask(__name__)

@flask_app.route('/')
@flask_app.route('/health')
def health():
    return "OK", 200

def send_telegram(text):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        requests.post(url, data={"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}, timeout=10)
    except:
        pass

def get_kyberswap_quote(from_token, to_token, amount_in_wei):
    url = "https://aggregator-api.kyberswap.com/polygon/api/v1/route/build"
    params = {
        "tokenIn": from_token,
        "tokenOut": to_token,
        "amountIn": amount_in_wei,
        "saveGas": "0",
        "gasInclude": "false",
    }
    headers = {"Accept": "application/json", "x-client-id": "arb_bot"}
    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get("data") and data["data"].get("routeSummary"):
                return int(data["data"]["routeSummary"]["amountOut"])
    except:
        pass
    return None

def get_1inch_quote(from_token, to_token, amount_in_wei):
    url = f"https://api.1inch.io/v5.0/137/quote"
    params = {
        "fromTokenAddress": from_token,
        "toTokenAddress": to_token,
        "amount": amount_in_wei,
    }
    try:
        response = requests.get(url, params=params, timeout=10)
        if response.status_code == 200:
            return int(response.json()['toTokenAmount'])
    except:
        pass
    return None

def check_arbitrage(token_symbol, token_address):
    usdc_decimals = 10**6
    amount_in_wei = int(AMOUNT_USDC * usdc_decimals)
    results = []
    
    buy_sources = [
        ("KyberSwap", get_kyberswap_quote(USDC, token_address, amount_in_wei)),
        ("1inch", get_1inch_quote(USDC, token_address, amount_in_wei)),
    ]
    
    for buy_dex, amount_token_wei in buy_sources:
        if not amount_token_wei:
            continue
        
        sell_sources = [
            ("KyberSwap", get_kyberswap_quote(token_address, USDC, amount_token_wei)),
            ("1inch", get_1inch_quote(token_address, USDC, amount_token_wei)),
        ]
        
        for sell_dex, amount_usdc_back_wei in sell_sources:
            if not amount_usdc_back_wei:
                continue
            
            amount_usdc_back = amount_usdc_back_wei / usdc_decimals
            profit = ((amount_usdc_back - AMOUNT_USDC) / AMOUNT_USDC) * 100
            
            if profit > MIN_PROFIT:
                results.append({
                    "token": token_symbol,
                    "profit": profit,
                    "amount_out": amount_usdc_back,
                    "buy_dex": buy_dex,
                    "sell_dex": sell_dex,
                })
    
    return max(results, key=lambda x: x["profit"]) if results else None

def get_swap_link(token_in, token_out, amount, dex):
    links = {
        "KyberSwap": f"https://app.kyberswap.com/#/swap?chain=polygon&tokenIn={token_in}&tokenOut={token_out}&amount={amount}",
        "1inch": f"https://app.1inch.io/#/137/unified/swap/{token_in}/{token_out}",
    }
    return links.get(dex, links["KyberSwap"])

def run_bot():
    """Запуск бота в отдельном потоке"""
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("Ошибка: TELEGRAM_TOKEN или CHAT_ID не заданы")
        return
    
    print(f"🚀 Бот запущен! Время: {datetime.now()}")
    print(f"🎯 Порог: {MIN_PROFIT}%")
    
    signal_count = 0
    last_date = datetime.now().date()
    
    send_telegram("✅ Арбитраж-бот запущен на Render! Ищу спреды от 2%...")
    
    while True:
        try:
            today = datetime.now().date()
            if today != last_date:
                signal_count = 0
                last_date = today
            
            for symbol, address in TOKENS.items():
                result = check_arbitrage(symbol, address)
                if result:
                    signal_count += 1
                    profit_emoji = "🟢" if result['profit'] < 3 else "🟡" if result['profit'] < 5 else "🔴"
                    
                    print(f"🔥 СИГНАЛ #{signal_count} | {datetime.now()}")
                    print(f"   Токен: {result['token']} | Профит: {result['profit']:.2f}%")
                    
                    message = f"""{profit_emoji} *Deal: USDC → {result['token']} → USDC*

📊 *Профит:* {result['profit']:.2f}% {profit_emoji}
💰 *Сумма:* ${AMOUNT_USDC} → ${result['amount_out']:.2f}

💱 *Маршрут:*
   Купить: *{result['buy_dex']}* | [Открыть]({get_swap_link(USDC, address, AMOUNT_USDC, result['buy_dex'])})
   Продать: *{result['sell_dex']}* | [Открыть]({get_swap_link(address, USDC, result['amount_out'], result['sell_dex'])})

⏱ *Действуй быстро!*"""
                    send_telegram(message)
            
            time.sleep(CHECK_INTERVAL)
            
        except Exception as e:
            print(f"Ошибка в цикле: {e}")
            time.sleep(30)

# Запуск Flask и бота
def start():
    # Запускаем бота в отдельном потоке
    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()
    # Запускаем Flask
    port = int(os.environ.get("PORT", 5000))
    flask_app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    start()