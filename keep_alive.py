from flask import Flask
from threading import Thread
import logging

logger = logging.getLogger(__name__)

app = Flask(__name__)

@app.route('/')
def home():
    return "Paicyxe Stars Bot is running!"

@app.route('/health')
def health():
    return "OK", 200

def run():
    """Запускает Flask-сервер в отдельном потоке."""
    try:
        app.run(host='0.0.0.0', port=8080)
    except Exception as e:
        logger.error(f"Flask server error: {e}")

def keep_alive():
    """Создаёт поток с веб-сервером, чтобы Render не усыплял бота."""
    t = Thread(target=run, daemon=True)
    t.start()
    logger.info("Keep-alive server started on port 8080")