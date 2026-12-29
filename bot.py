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

MENSAJE_GUIA = (
    "📚 ¡Bienvenid@ a la biblioteca GL NOVELS! 🏳️‍🌈\n\n"
    "🤖 Soy GLBOOKS, el bot asistente del grupo. Así es como puedes pedir tus libros:\n\n"
    "1️⃣ Entra únicamente al tema abierto # 📚CHAT📚.\n"
    "2️⃣ Escribe el título del libro o el nombre de la autora (mínimo 4 letras, sin usar /).\n"
    "3️⃣ Te responderé al instante con un botón azul (📥) que te llevará directo al archivo en su apartado correspondiente.\n\n"
    "💡 Consejos para buscar mejor:\n"
    "• Escribe una palabra clave del título (ejemplo: Alluring en vez de frases largas).\n"
    "• Si aún no está disponible, te avisaré para que la administradora lo tenga en cuenta."
)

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

async def es_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    mensaje = update.message
    if not mensaje:
        return False
    # Permitir si escribe en modo administradora anónima
    if mensaje.sender_chat and mensaje.sender_chat.id == GRUPO_ID:
        return True
    usuario = await context.bot.get_chat_member(GRUPO_ID, mensaje.from_user.id)
    return usuario.status in ["administrator", "creator"]

async def ver_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje:
        return
    tema = mensaje.message_thread_id or 1
    await mensaje.reply_text(f"GRUPO_ID: {mensaje.chat_id}\nTEMA_CHAT_ID: {tema}")

async def enviar_ayuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje:
        return
    await mensaje.reply_text(MENSAJE_GUIA)

async def borrar_libro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje or mensaje.chat_id != GRUPO_ID:
        return

    if not await es_admin(update, context):
        await mensaje.reply_text("⛔ Solo las administradoras pueden borrar libros de la base de datos.")
        return

    if not context.args:
        await mensaje.reply_text("⚠️ Escribe el nombre del libro que quieres borrar.\nEjemplo: /borrar Alluring")
        return

    termino = " ".join(context.args).strip().lower()
    resultado = coleccion_libros.delete_many({"busqueda": {"$regex": termino}})

    if resultado.deleted_count > 0:
        await mensaje.reply_text(f"🗑️ Listo: se eliminaron {resultado.deleted_count} registro(s) que coincidían con '{termino}'.")
    else:
        await mensaje.reply_text(f"❌ No encontré ningún libro guardado con '{termino}'.")

async def limpiar_duplicados(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje or mensaje.chat_id != GRUPO_ID:
        return

    if not await es_admin(update, context):
        await mensaje.reply_text("⛔ Solo las administradoras pueden usar este comando.")
        return

    # Obtener todos los libros ordenados del más reciente al más antiguo
    todos = list(coleccion_libros.find().sort("mensaje_id", -1))
    vistos = set()
    ids_a_borrar = []
    titulos_repetidos = set()

    for libro in todos:
        clave = libro.get("titulo", "").strip().lower()
        if clave in vistos:
            ids_a_borrar.append(libro["_id"])
            titulos_repetidos.add(libro.get("titulo", clave))
        else:
            vistos.add(clave)

    if ids_a_borrar:
        coleccion_libros.delete_many({"_id": {"$in": ids_a_borrar}})
        lista_nombres = "\n• ".join(list(titulos_repetidos)[:15])
        await mensaje.reply_text(
            f"🧹 Limpieza completada: eliminé {len(ids_a_borrar)} copia(s) duplicada(s) y conservé los enlaces más recientes.\n\n"
            f"📚 Libros que estaban repetidos:\n• {lista_nombres}"
        )
    else:
        await mensaje.reply_text("✅ Tu biblioteca está limpia: no hay ningún libro duplicado en la base de datos.")

async def bienvenida_nuevo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mensaje = update.message
    if not mensaje or mensaje.chat_id != GRUPO_ID:
        return
    if mensaje.new_chat_members:
        await context.bot.send_message(
            chat_id=GRUPO_ID,
            message_thread_id=TEMA_CHAT_ID,
            text=MENSAJE_GUIA
        )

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
    app.add_handler(CommandHandler("ayuda", enviar_ayuda))
    app.add_handler(CommandHandler("borrar", borrar_libro))
    app.add_handler(CommandHandler("duplicados", limpiar_duplicados))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, bienvenida_nuevo))
    app.add_handler(MessageHandler(filters.Document.ALL, indexar_libro))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, buscar_libro))
    app.run_polling()

if __name__ == "__main__":
    main()
