# QUANT-12 — fase 1
Python 3.10+. Desde esta carpeta: `python -m venv .venv`, activar el entorno, `pip install -r requirements.txt`, `python -m uvicorn main:app --host 127.0.0.1 --port 8000`. Abrir http://127.0.0.1:8000.
Windows PowerShell: `.\.venv\Scripts\Activate.ps1`. Linux: `source .venv/bin/activate`.
Consulta pública BTCUSDT de Binance cada 15 segundos; disponibilidad regional no verificada. Guarda cotizaciones en SQLite. No usa credenciales ni coloca órdenes. Los 12 agentes son estados de interfaz, no 12 procesos independientes. No hay estrategia, conversión COP/USDT, simulación de fills, backtesting ni WebSockets todavía. La interfaz inicial usa HTML/JS sin React para reducir dependencias. No hay rentabilidad validada. Ctrl+C detiene el proceso.
