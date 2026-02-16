#!/usr/bin/env python3
"""
Task Manager Bot for Telegram - Versión 3
Con Airtable, recordatorios y fechas
"""

import logging
import json
import os
from datetime import datetime, timedelta
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    JobQueue,
)
import requests
from pyairtable import Api

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Configuración Airtable (desde variables de entorno)
AIRTABLE_TOKEN = os.getenv("AIRTABLE_TOKEN")
AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_TABLE_NAME = "Tareas"

# Log de configuración
if AIRTABLE_TOKEN and AIRTABLE_BASE_ID:
    logger.info("✅ Airtable configurado correctamente")
else:
    logger.warning("⚠️ Airtable no configurado. Las tareas se guardarán solo en memoria.")

# Almacenamiento local
user_tasks = {}
user_states = {}

TAGS = ["urgente", "para hoy", "seguimiento"]

def get_user_tasks(user_id):
    if user_id not in user_tasks:
        user_tasks[user_id] = []
    return user_tasks[user_id]

def get_main_keyboard():
    keyboard = [
        ["➕ Crear Tarea"],
        ["📋 Ver Tareas"],
        ["📊 Resumen"],
        ["⚙️ Configuración"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)

def get_tags_keyboard():
    keyboard = [
        ["🔴 urgente"],
        ["📅 para hoy"],
        ["👁️ seguimiento"],
        ["❌ Cancelar"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)

def get_date_keyboard():
    """Teclado para seleccionar fecha"""
    today = datetime.now()
    tomorrow = today + timedelta(days=1)
    next_week = today + timedelta(days=7)
    
    keyboard = [
        [f"📅 Hoy ({today.strftime('%d/%m')})"],
        [f"📅 Mañana ({tomorrow.strftime('%d/%m')})"],
        [f"📅 Próxima semana ({next_week.strftime('%d/%m')})"],
        ["📆 Otra fecha"],
        ["❌ Cancelar"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)

def get_time_keyboard():
    """Teclado para seleccionar hora"""
    keyboard = [
        ["🕐 09:00 AM"],
        ["🕑 12:00 PM"],
        ["🕒 03:00 PM"],
        ["🕓 06:00 PM"],
        ["🕔 Otra hora"],
        ["❌ Cancelar"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)

def save_task_to_airtable(user_id, task):
    """Guardar tarea en Airtable"""
    if not AIRTABLE_TOKEN or not AIRTABLE_BASE_ID:
        logger.warning("Airtable no configurado")
        return False
    
    try:
        api = Api(AIRTABLE_TOKEN)
        table = api.table(AIRTABLE_BASE_ID, AIRTABLE_TABLE_NAME)
        
        record = {
            "fields": {
                "Usuario ID": str(user_id),
                "Descripción": task['description'],
                "Etiqueta": task['tag'],
                "Estado": task['status'],
                "Fecha": task.get('date', ''),
                "Hora": task.get('time', ''),
                "Creada": task['created'],
                "Recordatorio": task.get('reminder_sent', False)
            }
        }
        
        table.create(record['fields'])
        logger.info(f"Tarea guardada en Airtable: {task['description']}")
        return True
    except Exception as e:
        logger.error(f"Error guardando en Airtable: {e}")
        return False

def save_task(user_id, description, tag, date=None, time=None):
    """Guardar nueva tarea"""
    task = {
        "id": len(get_user_tasks(user_id)) + 1,
        "description": description,
        "tag": tag,
        "status": "Pendiente",
        "date": date,
        "time": time,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "reminder_sent": False
    }
    get_user_tasks(user_id).append(task)
    
    # Guardar en Airtable
    save_task_to_airtable(user_id, task)
    
    return task

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /start"""
    user_id = update.effective_user.id
    await update.message.reply_text(
        f"👋 ¡Hola {update.effective_user.first_name}!\n\n"
        f"Bienvenido a tu gestor de tareas con recordatorios.\n\n"
        f"¿Qué deseas hacer?",
        reply_markup=get_main_keyboard()
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejar todos los mensajes"""
    user_id = update.effective_user.id
    text = update.message.text
    
    # Inicializar estado del usuario
    if user_id not in user_states:
        user_states[user_id] = {}
    
    state = user_states[user_id]
    
    # ==================== CREAR TAREA ====================
    if text == "➕ Crear Tarea":
        state['mode'] = 'create_task'
        await update.message.reply_text(
            "📝 Escribe la descripción de tu tarea:\n\n"
            "Ejemplo: Comprar leche, Llamar al cliente, etc.",
            reply_markup=ReplyKeyboardMarkup([["❌ Cancelar"]], resize_keyboard=True)
        )
    
    # CREAR TAREA - Descripción
    elif state.get('mode') == 'create_task' and text != "❌ Cancelar":
        state['task_description'] = text
        state['mode'] = 'select_tag'
        await update.message.reply_text(
            f"✅ Tarea: {text}\n\n"
            f"🏷️ Ahora selecciona una etiqueta:",
            reply_markup=get_tags_keyboard()
        )
    
    # CREAR TAREA - Etiqueta
    elif state.get('mode') == 'select_tag':
        tag_map = {
            "🔴 urgente": "urgente",
            "📅 para hoy": "para hoy",
            "👁️ seguimiento": "seguimiento"
        }
        
        if text in tag_map:
            state['task_tag'] = tag_map[text]
            state['mode'] = 'select_date'
            await update.message.reply_text(
                f"✅ Etiqueta: {state['task_tag']}\n\n"
                f"📅 ¿Cuándo es la tarea?",
                reply_markup=get_date_keyboard()
            )
        elif text == "❌ Cancelar":
            state['mode'] = None
            await update.message.reply_text(
                "Operación cancelada.",
                reply_markup=get_main_keyboard()
            )
        else:
            await update.message.reply_text(
                "Por favor, selecciona una etiqueta válida:",
                reply_markup=get_tags_keyboard()
            )
    
    # CREAR TAREA - Fecha
    elif state.get('mode') == 'select_date':
        today = datetime.now()
        tomorrow = today + timedelta(days=1)
        next_week = today + timedelta(days=7)
        
        date_map = {
            f"📅 Hoy ({today.strftime('%d/%m')})": today.strftime("%Y-%m-%d"),
            f"📅 Mañana ({tomorrow.strftime('%d/%m')})": tomorrow.strftime("%Y-%m-%d"),
            f"📅 Próxima semana ({next_week.strftime('%d/%m')})": next_week.strftime("%Y-%m-%d"),
        }
        
        if text in date_map:
            state['task_date'] = date_map[text]
            state['mode'] = 'select_time'
            await update.message.reply_text(
                f"✅ Fecha: {text}\n\n"
                f"🕐 ¿A qué hora?",
                reply_markup=get_time_keyboard()
            )
        elif text == "📆 Otra fecha":
            state['mode'] = 'custom_date'
            await update.message.reply_text(
                "📆 Escribe la fecha en formato DD/MM/YYYY\n\n"
                "Ejemplo: 20/02/2026",
                reply_markup=ReplyKeyboardMarkup([["❌ Cancelar"]], resize_keyboard=True)
            )
        elif text == "❌ Cancelar":
            state['mode'] = None
            await update.message.reply_text(
                "Operación cancelada.",
                reply_markup=get_main_keyboard()
            )
        else:
            await update.message.reply_text(
                "Por favor, selecciona una fecha válida:",
                reply_markup=get_date_keyboard()
            )
    
    # CREAR TAREA - Fecha Personalizada
    elif state.get('mode') == 'custom_date':
        try:
            date_obj = datetime.strptime(text, "%d/%m/%Y")
            state['task_date'] = date_obj.strftime("%Y-%m-%d")
            state['mode'] = 'select_time'
            await update.message.reply_text(
                f"✅ Fecha: {text}\n\n"
                f"🕐 ¿A qué hora?",
                reply_markup=get_time_keyboard()
            )
        except ValueError:
            await update.message.reply_text(
                "❌ Formato inválido. Usa DD/MM/YYYY\n\n"
                "Ejemplo: 20/02/2026",
                reply_markup=ReplyKeyboardMarkup([["❌ Cancelar"]], resize_keyboard=True)
            )
    
    # CREAR TAREA - Hora
    elif state.get('mode') == 'select_time':
        time_map = {
            "🕐 09:00 AM": "09:00",
            "🕑 12:00 PM": "12:00",
            "🕒 03:00 PM": "15:00",
            "🕓 06:00 PM": "18:00",
        }
        
        if text in time_map:
            state['task_time'] = time_map[text]
            
            # Crear la tarea
            task = save_task(
                user_id,
                state['task_description'],
                state['task_tag'],
                state['task_date'],
                state['task_time']
            )
            
            state['mode'] = None
            await update.message.reply_text(
                f"✅ ¡Tarea Creada!\n\n"
                f"📝 {task['description']}\n"
                f"🏷️ {task['tag']}\n"
                f"📅 {task['date']} a las {task['time']}\n\n"
                f"🔔 Te recordaré en esa fecha y hora",
                reply_markup=get_main_keyboard()
            )
            
            # Programar recordatorio
            schedule_reminder(context, user_id, task)
        
        elif text == "🕔 Otra hora":
            state['mode'] = 'custom_time'
            await update.message.reply_text(
                "🕐 Escribe la hora en formato HH:MM (24 horas)\n\n"
                "Ejemplo: 14:30",
                reply_markup=ReplyKeyboardMarkup([["❌ Cancelar"]], resize_keyboard=True)
            )
        elif text == "❌ Cancelar":
            state['mode'] = None
            await update.message.reply_text(
                "Operación cancelada.",
                reply_markup=get_main_keyboard()
            )
        else:
            await update.message.reply_text(
                "Por favor, selecciona una hora válida:",
                reply_markup=get_time_keyboard()
            )
    
    # CREAR TAREA - Hora Personalizada
    elif state.get('mode') == 'custom_time':
        try:
            time_obj = datetime.strptime(text, "%H:%M")
            state['task_time'] = time_obj.strftime("%H:%M")
            
            # Crear la tarea
            task = save_task(
                user_id,
                state['task_description'],
                state['task_tag'],
                state['task_date'],
                state['task_time']
            )
            
            state['mode'] = None
            await update.message.reply_text(
                f"✅ ¡Tarea Creada!\n\n"
                f"📝 {task['description']}\n"
                f"🏷️ {task['tag']}\n"
                f"📅 {task['date']} a las {task['time']}\n\n"
                f"🔔 Te recordaré en esa fecha y hora",
                reply_markup=get_main_keyboard()
            )
            
            # Programar recordatorio
            schedule_reminder(context, user_id, task)
        except ValueError:
            await update.message.reply_text(
                "❌ Formato inválido. Usa HH:MM\n\n"
                "Ejemplo: 14:30",
                reply_markup=ReplyKeyboardMarkup([["❌ Cancelar"]], resize_keyboard=True)
            )
    
    # ==================== VER TAREAS ====================
    elif text == "📋 Ver Tareas":
        tasks = get_user_tasks(user_id)
        if not tasks:
            await update.message.reply_text(
                "📋 No tienes tareas aún.\n\n"
                "¡Crea una nueva!",
                reply_markup=get_main_keyboard()
            )
        else:
            task_list = "📋 **Tus Tareas:**\n\n"
            for i, task in enumerate(tasks, 1):
                status_emoji = "✅" if task["status"] == "Realizado" else "⏳" if task["status"] == "Pospuesto" else "⭕"
                task_list += f"{i}. {status_emoji} {task['description']}\n"
                task_list += f"   🏷️ {task['tag']} | 📊 {task['status']}\n"
                if task['date'] and task['time']:
                    task_list += f"   📅 {task['date']} a las {task['time']}\n"
                task_list += "\n"
            
            task_list += "💡 Escribe el número de la tarea para ver opciones"
            state['mode'] = 'select_task'
            await update.message.reply_text(
                task_list,
                reply_markup=ReplyKeyboardMarkup([["🔙 Volver"]], resize_keyboard=True)
            )
    
    # SELECCIONAR TAREA
    elif state.get('mode') == 'select_task':
        if text == "🔙 Volver":
            state['mode'] = None
            await update.message.reply_text(
                "Volviendo al menú principal...",
                reply_markup=get_main_keyboard()
            )
        else:
            try:
                task_num = int(text) - 1
                tasks = get_user_tasks(user_id)
                if 0 <= task_num < len(tasks):
                    task = tasks[task_num]
                    state['selected_task_id'] = task['id']
                    state['mode'] = 'task_actions'
                    
                    keyboard = [
                        ["✅ Realizado"],
                        ["⏳ Posponer"],
                        ["⭕ Pendiente"],
                        ["🗑️ Eliminar"],
                        ["🔙 Volver"]
                    ]
                    
                    task_info = f"📝 {task['description']}\n\n"
                    task_info += f"🏷️ {task['tag']}\n"
                    task_info += f"📊 {task['status']}\n"
                    if task['date'] and task['time']:
                        task_info += f"📅 {task['date']} a las {task['time']}\n"
                    task_info += f"\n¿Qué deseas hacer?"
                    
                    await update.message.reply_text(
                        task_info,
                        reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
                    )
                else:
                    await update.message.reply_text("Número inválido. Intenta de nuevo.")
            except ValueError:
                await update.message.reply_text("Por favor, escribe un número válido.")
    
    # ACCIONES DE TAREA
    elif state.get('mode') == 'task_actions':
        if text == "🔙 Volver":
            state['mode'] = None
            await update.message.reply_text(
                "Volviendo al menú principal...",
                reply_markup=get_main_keyboard()
            )
        else:
            task_id = state.get('selected_task_id')
            tasks = get_user_tasks(user_id)
            task = next((t for t in tasks if t['id'] == task_id), None)
            
            if task:
                if text == "✅ Realizado":
                    task['status'] = "Realizado"
                    msg = "✅ Tarea marcada como realizada"
                elif text == "⏳ Posponer":
                    task['status'] = "Pospuesto"
                    msg = "⏳ Tarea pospuesta"
                elif text == "⭕ Pendiente":
                    task['status'] = "Pendiente"
                    msg = "⭕ Tarea marcada como pendiente"
                elif text == "🗑️ Eliminar":
                    user_tasks[user_id].remove(task)
                    msg = "🗑️ Tarea eliminada"
                else:
                    msg = "Opción no válida"
                
                state['mode'] = None
                await update.message.reply_text(
                    f"{msg}\n\n✅ Listo!",
                    reply_markup=get_main_keyboard()
                )
    
    # ==================== RESUMEN ====================
    elif text == "📊 Resumen":
        tasks = get_user_tasks(user_id)
        pending = [t for t in tasks if t['status'] == 'Pendiente']
        done = [t for t in tasks if t['status'] == 'Realizado']
        postponed = [t for t in tasks if t['status'] == 'Pospuesto']
        
        summary = f"📊 **Resumen de Tareas**\n\n"
        summary += f"⭕ Pendientes: {len(pending)}\n"
        summary += f"✅ Realizadas: {len(done)}\n"
        summary += f"⏳ Pospuestas: {len(postponed)}\n"
        summary += f"📈 Total: {len(tasks)}\n\n"
        
        if pending:
            summary += "**⭕ Pendientes:**\n"
            for task in pending:
                summary += f"  • {task['description']} ({task['tag']})"
                if task['date'] and task['time']:
                    summary += f" - {task['date']} {task['time']}"
                summary += "\n"
        
        if postponed:
            summary += "\n**⏳ Pospuestas:**\n"
            for task in postponed:
                summary += f"  • {task['description']} ({task['tag']})"
                if task['date'] and task['time']:
                    summary += f" - {task['date']} {task['time']}"
                summary += "\n"
        
        await update.message.reply_text(
            summary,
            reply_markup=get_main_keyboard(),
            parse_mode="Markdown"
        )
    
    # ==================== CONFIGURACIÓN ====================
    elif text == "⚙️ Configuración":
        config_text = "⚙️ **Configuración**\n\n"
        config_text += "🔗 Airtable: "
        if AIRTABLE_TOKEN and AIRTABLE_BASE_ID:
            config_text += "✅ Conectado\n"
        else:
            config_text += "❌ No conectado\n"
        config_text += "\n💡 Para conectar Airtable, contacta al administrador"
        
        await update.message.reply_text(
            config_text,
            reply_markup=get_main_keyboard(),
            parse_mode="Markdown"
        )
    
    # CANCELAR
    elif text == "❌ Cancelar":
        state['mode'] = None
        await update.message.reply_text(
            "Operación cancelada.",
            reply_markup=get_main_keyboard()
        )

def schedule_reminder(context: ContextTypes.DEFAULT_TYPE, user_id: int, task: dict):
    """Programar recordatorio para una tarea"""
    try:
        # Combinar fecha y hora
        reminder_datetime = datetime.strptime(
            f"{task['date']} {task['time']}", 
            "%Y-%m-%d %H:%M"
        )
        
        # Calcular tiempo hasta el recordatorio
        now = datetime.now()
        time_until = reminder_datetime - now
        
        if time_until.total_seconds() > 0:
            # Programar el recordatorio
            context.job_queue.run_once(
                send_reminder,
                when=time_until.total_seconds(),
                data={'user_id': user_id, 'task': task},
                name=f"reminder_{user_id}_{task['id']}"
            )
            logger.info(f"Recordatorio programado para {reminder_datetime}")
    except Exception as e:
        logger.error(f"Error programando recordatorio: {e}")

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Enviar recordatorio"""
    try:
        data = context.job.data
        user_id = data['user_id']
        task = data['task']
        
        message = (
            f"🔔 **¡Recordatorio!**\n\n"
            f"📝 {task['description']}\n"
            f"🏷️ {task['tag']}\n"
            f"📅 {task['date']} a las {task['time']}\n\n"
            f"¡Es hora de hacer esta tarea!"
        )
        
        await context.bot.send_message(
            chat_id=user_id,
            text=message,
            parse_mode="Markdown"
        )
        logger.info(f"Recordatorio enviado a {user_id}")
    except Exception as e:
        logger.error(f"Error enviando recordatorio: {e}")

def main():
    TOKEN = "8162725730:AAHZ66hQiYgKayvUcheKGKbqwaKgvK30UQE"
    app = Application.builder().token(TOKEN).build()
    
    # Agregar handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("🤖 Bot iniciado (Versión 3 - Con recordatorios y fechas)...")
    app.run_polling()

if __name__ == '__main__':
    main()
