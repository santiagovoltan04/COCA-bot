import os
import time
import threading
import requests
from datetime import datetime
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ============================================================
# ⚙️  CONFIGURACIÓN — Railway lee estas variables automáticamente
# ============================================================

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
DESCUENTO_MINIMO = int(os.environ.get("DESCUENTO_MINIMO", "35"))
INTERVALO_MINUTOS = int(os.environ.get("INTERVALO_MINUTOS", "10"))

API_URL = "https://tienda.coca-cola.com.ar/api/catalog_system/pub/products/search"
STORE_URL = "https://tienda.coca-cola.com.ar"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}

# ============================================================
# 🔍 FUNCIONES PARA CONSULTAR LA TIENDA
# ============================================================

def obtener_productos(pagina=0, cantidad=50):
    params = {
        "_from": pagina * cantidad,
        "_to": (pagina * cantidad) + cantidad - 1,
        "O": "OrderByReleaseDateDESC"
    }
    try:
        resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"❌ Error al consultar la tienda: {e}")
        return []

def calcular_descuento(precio_lista, precio_oferta):
    if precio_lista and precio_oferta and precio_lista > 0:
        return round((1 - precio_oferta / precio_lista) * 100)
    return 0

def analizar_productos(productos):
    con_stock = []
    con_descuento = []

    for prod in productos:
        nombre = prod.get("productName", "Producto sin nombre")
        link = STORE_URL + prod.get("link", "")

        for item in prod.get("items", []):
            for seller in item.get("sellers", []):
                offer = seller.get("commertialOffer", {})
                disponible = offer.get("IsAvailable", False)
                precio_oferta = offer.get("Price", 0)
                precio_lista = offer.get("ListPrice", 0)
                cantidad = offer.get("AvailableQuantity", 0)

                if disponible and cantidad > 0:
                    descuento = calcular_descuento(precio_lista, precio_oferta)
                    info = {
                        "nombre": nombre,
                        "precio": precio_oferta,
                        "precio_lista": precio_lista,
                        "descuento": descuento,
                        "cantidad": cantidad,
                        "link": link
                    }
                    con_stock.append(info)
                    if descuento >= DESCUENTO_MINIMO:
                        con_descuento.append(info)
                    break

    return con_stock, con_descuento

def revisar_tienda():
    print(f"🔄 Revisando tienda... {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    todos = []
    for pagina in range(3):
        lote = obtener_productos(pagina)
        if not lote:
            break
        todos.extend(lote)
    return analizar_productos(todos)

# ============================================================
# 📨 FUNCIONES PARA TELEGRAM
# ============================================================

def enviar_mensaje(texto):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        return resp.status_code == 200
    except Exception as e:
        print(f"❌ Error enviando mensaje: {e}")
        return False

def formatear_alerta_stock(productos):
    texto = "🥤 <b>¡HAY STOCK EN TIENDA COCA!</b>\n\n"
    for p in productos[:10]:
        descuento_txt = f" (-{p['descuento']}%)" if p['descuento'] > 0 else ""
        texto += f"• <b>{p['nombre']}</b>{descuento_txt}\n"
        texto += f"  💰 ${p['precio']:,.0f}\n"
        texto += f"  🔗 <a href='{p['link']}'>Ver producto</a>\n\n"
    if len(productos) > 10:
        texto += f"...y {len(productos) - 10} productos más.\n"
    texto += f"\n🕐 {datetime.now().strftime('%d/%m %H:%M')}"
    return texto

def formatear_alerta_descuento(productos):
    texto = f"🏷️ <b>¡DESCUENTOS DE {DESCUENTO_MINIMO}% O MÁS EN TIENDA COCA!</b>\n\n"
    for p in productos[:10]:
        texto += f"🔥 <b>{p['nombre']}</b>\n"
        texto += f"   -{p['descuento']}% → <b>${p['precio']:,.0f}</b> (antes ${p['precio_lista']:,.0f})\n"
        texto += f"   🔗 <a href='{p['link']}'>Comprar ahora</a>\n\n"
    if len(productos) > 10:
        texto += f"...y {len(productos) - 10} ofertas más.\n"
    texto += f"\n🕐 {datetime.now().strftime('%d/%m %H:%M')}"
    return texto

# ============================================================
# 🤖 COMANDOS DEL BOT
# ============================================================

async def comando_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🥤 <b>Bot Tienda Coca activo!</b>\n\n"
        "Comandos disponibles:\n"
        "• /stock — Ver stock actual\n"
        "• /ofertas — Ver descuentos actuales\n"
        "• /estado — Ver resumen general",
        parse_mode="HTML"
    )

async def comando_stock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 Consultando la tienda, esperá un momento...")
    stock, _ = revisar_tienda()
    if stock:
        await update.message.reply_text(formatear_alerta_stock(stock), parse_mode="HTML", disable_web_page_preview=True)
    else:
        await update.message.reply_text("😔 No hay stock disponible en este momento.")

async def comando_ofertas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 Buscando ofertas...")
    _, descuentos = revisar_tienda()
    if descuentos:
        await update.message.reply_text(formatear_alerta_descuento(descuentos), parse_mode="HTML", disable_web_page_preview=True)
    else:
        await update.message.reply_text(f"😔 No hay descuentos de {DESCUENTO_MINIMO}%+ en este momento.")

async def comando_estado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    stock, descuentos = revisar_tienda()
    msg = (
        f"📊 <b>Estado actual - Tienda Coca</b>\n\n"
        f"📦 Productos con stock: <b>{len(stock)}</b>\n"
        f"🏷️ Ofertas {DESCUENTO_MINIMO}%+: <b>{len(descuentos)}</b>\n"
        f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    await update.message.reply_text(msg, parse_mode="HTML")

# ============================================================
# ⏰ MONITOR AUTOMÁTICO (corre en segundo plano)
# ============================================================

estado_anterior = {
    "productos_con_stock": set(),
    "productos_con_descuento": set()
}

def monitoreo_automatico():
    print(f"🚀 Monitor automático iniciado (cada {INTERVALO_MINUTOS} minutos)")
    # Primera corrida: cargar estado sin alertar (evita spam al arrancar)
    try:
        stock, descuentos = revisar_tienda()
        estado_anterior["productos_con_stock"] = {p["nombre"] for p in stock}
        estado_anterior["productos_con_descuento"] = {p["nombre"] for p in descuentos}
        print(f"📋 Estado inicial cargado | Stock: {len(stock)} | Ofertas: {len(descuentos)}")
    except Exception as e:
        print(f"❌ Error en carga inicial: {e}")

    while True:
        time.sleep(INTERVALO_MINUTOS * 60)
        try:
            stock, descuentos = revisar_tienda()

            nombres_stock_actual = {p["nombre"] for p in stock}
            nuevos_stock = nombres_stock_actual - estado_anterior["productos_con_stock"]
            if nuevos_stock:
                print(f"📦 Nuevo stock: {nuevos_stock}")
                enviar_mensaje(formatear_alerta_stock(stock))

            nombres_desc_actual = {p["nombre"] for p in descuentos}
            nuevos_desc = nombres_desc_actual - estado_anterior["productos_con_descuento"]
            if nuevos_desc:
                print(f"🏷️ Nuevas ofertas: {nuevos_desc}")
                enviar_mensaje(formatear_alerta_descuento(descuentos))

            estado_anterior["productos_con_stock"] = nombres_stock_actual
            estado_anterior["productos_con_descuento"] = nombres_desc_actual

            print(f"✅ Revisión OK | Stock: {len(stock)} | Ofertas: {len(descuentos)}")

        except Exception as e:
            print(f"❌ Error en monitor: {e}")

# ============================================================
# ▶️  ARRANQUE
# ============================================================

if __name__ == "__main__":
    # Mensaje de inicio
    enviar_mensaje("🤖 <b>Bot Tienda Coca iniciado!</b>\n\nMonitoreando stock y descuentos del 35%+.\n\nComandos: /stock /ofertas /estado")

    # Monitor en hilo de fondo
    hilo = threading.Thread(target=monitoreo_automatico, daemon=True)
    hilo.start()

    # Bot de Telegram
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", comando_start))
    app.add_handler(CommandHandler("stock", comando_stock))
    app.add_handler(CommandHandler("ofertas", comando_ofertas))
    app.add_handler(CommandHandler("estado", comando_estado))

    print("🤖 Bot corriendo...")
    app.run_polling()
