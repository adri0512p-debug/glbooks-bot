import os
import threading
import certifi
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, MessageHandler, CommandHandler, filters, ContextTypes
from pymongo import MongoClient

TOKEN = os.environ.get("BOT_TOKEN")
MONGO_URL = os.environ.get("MONGO_URL")
GRUPO_ID = int(os.environ.get("GRUPO_ID"))
TEMA_CHAT_ID = int(os.environ.get("TEMA_CHAT_ID"))

cliente = MongoClient(MONGO_URL, tlsCAFile=certifi.where())
db = cliente["biblioteca_gl"]
coleccion_libros = db["libros"]

class ServidorWeb(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"GLBOOKS funcionando")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

def iniciar_web():
    puerto = int(os.environ.get("PORT", 10000))
    servidor = HTTPServer(("0.0.0.0", puerto), ServidorWeb)
    servidor.serve_forever()

async def ver_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje:
        return
    tema = mensaje.message_thread_id or 1
    await mensaje.reply_text(f"GRUPO_ID: {mensaje.chat_id}\nTEMA_CHAT_ID: {tema}")

async def indexar_libro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje or mensaje.chat_id != GRUPO_ID:
        return

    if mensaje.document:
        nombre_archivo = mensaje.document.file_name or ""
        descripcion = mensaje.caption or ""
        texto_busqueda = f"{nombre_archivo} {descripcion}".lower()

        chat_id_limpio = str(GRUPO_ID).replace("-100", "")
        tema_id = mensaje.message_thread_id or 1
        base_tg = "https://t.me" + "/c/"
        enlace_directo = f"{base_tg}{chat_id_limpio}/{tema_id}/{mensaje.message_id}"

        coleccion_libros.update_one(
            {"mensaje_id": mensaje.message_id},
            {"$set": {
                "titulo": nombre_archivo or descripcion[:50],
                "busqueda": texto_busqueda,
                "enlace": enlace_directo
            }},
            upsert=True
        )

async def buscar_libro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje or not mensaje.text or mensaje.chat_id != GRUPO_ID:
        return

    tema_actual = mensaje.message_thread_id or 1
    if tema_actual != TEMA_CHAT_ID:
        return

    consulta = mensaje.text.strip().lower()
    if len(consulta) < 4:
        return

    resultados = list(coleccion_libros.find({"busqueda": {"$regex": consulta}}).limit(5))

    if resultados:
        botones = []
        for libro in resultados:
            botones.append([InlineKeyboardButton(text=f"📥 {libro['titulo']}", url=libro['enlace'])])
        
        teclado = InlineKeyboardMarkup(botones)
        await mensaje.reply_text(
            f"📚 Encontré estos libros para {mensaje.text}:",
            reply_markup=teclado
        )
    else:
        await mensaje.reply_text(
            f"❌ No encontré '{mensaje.text}' en la biblioteca todavía. Verifica que esté bien escrito o espera a que la administradora lo suba."
        )

def main():
    threading.Thread(target=iniciar_web, daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("id", ver_id))
    app.add_handler(MessageHandler(filters.Document.ALL, indexar_libro))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, buscar_libro))
    app.run_polling()

if __name__ == "__main__":
    main()
