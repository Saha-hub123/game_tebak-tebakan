# game_data.py

HOST = '127.0.0.1'
PORT = 8888

# Format Data Soal sekarang: {"q": "...", "a": "...", "active": True}
# Default soal awal
DEFAULT_SOAL = [
    {"q": "Binatang apa yang jago berenang?", "a": "bebek", "active": True},
    {"q": "Gajah terbang kelihatan apanya?", "a": "bohongnya", "active": True},
    {"q": "Pintu apa yang didorong sepuluh orang pun tidak terbuka?", "a": "pintu geser", "active": True}
]