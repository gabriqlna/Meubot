from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, ContextTypes,
    CallbackQueryHandler, ConversationHandler, MessageHandler, filters
)
import requests
from bs4 import BeautifulSoup
import re
import json
from datetime import datetime
import asyncio
import matplotlib.pyplot as plt
import io

# --- Configurações ---
TELEGRAM_TOKEN = "8453174625:AAEQSD-T9DWUIHLGj5mmgc4OimH7xfR3fdM"

# --- Estados ---
ESPERAR_URL, DEFINIR_PRECO, AGUARDAR_UPDATE = range(3)

# Armazena produtos por usuário e histórico
usuarios_monitoramento = {}
historico_precos = {}

# --- Função para pegar dados do produto Shopee ---
def pegar_produto_shopee(url):
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        response = requests.get(url, headers=headers)
        soup = BeautifulSoup(response.text, "lxml")
        script = soup.find("script", text=re.compile("window.__INITIAL_STATE__"))
        json_text = re.search(r'window\.__INITIAL_STATE__\s*=\s*(\{.*\});', script.string).group(1)
        data = json.loads(json_text)
        for key in data['items']:
            item = data['items'][key]
            nome = item['name']
            preco = item['price'] / 100000
            imagem = item['images'][0] if 'images' in item and item['images'] else None
            return {"nome": nome, "preco": preco, "imagem": imagem, "url": url}
    except Exception as e:
        print("Erro ao pegar produto:", e)
        return {"nome": "Produto", "preco": None, "imagem": None, "url": url}

# --- Função para pegar produtos mais populares (exemplo fixo) ---
def produtos_populares_shopee():
    # Aqui você poderia integrar uma API ou scraping real, mas vamos usar exemplos fixos
    return [
        {"url": "https://shopee.com.br/produto1", "preco_alerta": 50.0},
        {"url": "https://shopee.com.br/produto2", "preco_alerta": 100.0},
        {"url": "https://shopee.com.br/produto3", "preco_alerta": 200.0}
    ]

# --- Comando /start ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "👋 Olá! Bem-vindo ao *Shopee Price Alert Bot Ultra Premium!* \n\n"
        "💡 Comandos:\n"
        "/add - Adicionar produto\n"
        "/dashboard - Ver e gerenciar produtos\n"
        "/cancel - Cancelar monitoramento\n"
    )
    await update.message.reply_text(msg, parse_mode='Markdown')

# --- Comando /add ---
async def add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📌 Envie o link do produto Shopee que deseja monitorar:")
    return ESPERAR_URL

# --- Receber URL ---
async def receber_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text
    context.user_data['url_produto'] = url
    await update.message.reply_text("📝 Agora digite o preço que deseja ser alertado (ex: 150.0):")
    return DEFINIR_PRECO

# --- Receber preço ---
async def definir_preco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    usuario_id = update.message.chat_id
    try:
        preco_desejado = float(update.message.text)
    except ValueError:
        await update.message.reply_text("❌ Valor inválido. Digite apenas números.")
        return DEFINIR_PRECO

    url = context.user_data['url_produto']
    produto_info = pegar_produto_shopee(url)
    produto_info['preco_alerta'] = preco_desejado

    if usuario_id not in usuarios_monitoramento:
        usuarios_monitoramento[usuario_id] = []
        historico_precos[usuario_id] = {}

    usuarios_monitoramento[usuario_id].append(produto_info)
    historico_precos[usuario_id][url] = [produto_info['preco']]

    await update.message.reply_text(f"✅ Produto adicionado com alerta <= R${preco_desejado}!\nUse /dashboard para gerenciar produtos.")

    if 'tarefa_monitoramento' not in context.user_data:
        context.user_data['tarefa_monitoramento'] = asyncio.create_task(monitorar_usuario(usuario_id))
        context.user_data['tarefa_populares'] = asyncio.create_task(adicionar_populares(usuario_id))

    return ConversationHandler.END

# --- Monitoramento com histórico e alertas ---
async def monitorar_usuario(usuario_id):
    while True:
        produtos = usuarios_monitoramento.get(usuario_id, [])
        hora = datetime.now().strftime("%H:%M %d/%m/%Y")
        for produto in produtos:
            dados = pegar_produto_shopee(produto['url'])
            preco_atual = dados['preco']
            if preco_atual is None:
                continue
            historico_precos[usuario_id][produto['url']].append(preco_atual)
            media = sum(historico_precos[usuario_id][produto['url']]) / len(historico_precos[usuario_id][produto['url']])

            if preco_atual <= produto['preco_alerta'] or preco_atual < media:
                texto = (
                    f"🎉 *ALERTA DE PREÇO!* \n"
                    f"{dados['nome']}\nPreço atual: R${preco_atual}\nMédia histórica: R${media:.2f}\n⏰ {hora}\n🔗 {dados['url']}"
                )
                if dados['imagem']:
                    await bot.send_photo(chat_id=usuario_id, photo=f"https://cf.shopee.com.br/file/{dados['imagem']}", caption=texto, parse_mode='Markdown')
                else:
                    await bot.send_message(chat_id=usuario_id, text=texto, parse_mode='Markdown')
        await asyncio.sleep(60)  # verifica a cada minuto

# --- Adicionar produtos populares a cada 6 horas ---
async def adicionar_populares(usuario_id):
    while True:
        populares = produtos_populares_shopee()
        for p in populares:
            produto_info = pegar_produto_shopee(p['url'])
            produto_info['preco_alerta'] = p['preco_alerta']
            if produto_info['url'] not in [x['url'] for x in usuarios_monitoramento.get(usuario_id, [])]:
                usuarios_monitoramento[usuario_id].append(produto_info)
                historico_precos[usuario_id][produto_info['url']] = [produto_info['preco']]
                await bot.send_message(usuario_id, f"🛒 Produto popular adicionado: {produto_info['nome']} | Alerta <= R${p['preco_alerta']}")
        await asyncio.sleep(6 * 3600)  # 6 horas

# --- Dashboard com gráficos históricos ---
async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    usuario_id = update.message.chat_id
    produtos = usuarios_monitoramento.get(usuario_id, [])
    if not produtos:
        await update.message.reply_text("❌ Nenhum produto cadastrado.")
        return

    produtos_sorted = sorted(produtos, key=lambda x: x['preco'])
    for i, p in enumerate(produtos_sorted):
        hist = historico_precos[usuario_id][p['url']]
        media = sum(hist) / len(hist)

        # Gerar gráfico
        plt.figure()
        plt.plot(hist, marker='o')
        plt.title(p['nome'])
        plt.xlabel('Verificações')
        plt.ylabel('Preço (R$)')
        plt.axhline(y=p['preco_alerta'], color='r', linestyle='--', label='Alerta')
        plt.legend()
        buf = io.BytesIO()
        plt.savefig(buf, format='png')
        buf.seek(0)
        plt.close()

        teclado = InlineKeyboardMarkup([
            [InlineKeyboardButton("🗑 Remover", callback_data=f"remover_{i}"),
             InlineKeyboardButton("✏️ Atualizar preço", callback_data=f"atualizar_{i}")]
        ])
        texto = f"{i+1}. {p['nome']}\nPreço atual: R${p['preco']} | Alerta: R${p['preco_alerta']}\nMédia histórica: R${media:.2f}\n🔗 {p['url']}"
        if p.get('imagem'):
            await update.message.reply_photo(p['imagem'], caption=texto, reply_markup=teclado)
        else:
            await update.message.reply_photo(buf, caption=texto, reply_markup=teclado)

# --- Callback para botões ---
async def botao_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    usuario_id = query.message.chat_id
    produtos = usuarios_monitoramento.get(usuario_id, [])
    produtos_sorted = sorted(produtos, key=lambda x: x['preco'])

    acao, indice_str = query.data.split("_")
    indice = int(indice_str)

    if acao == "remover":
        if 0 <= indice < len(produtos_sorted):
            produto = produtos_sorted[indice]
            produtos.remove(produto)
            historico_precos[usuario_id].pop(produto['url'], None)
            await query.message.edit_caption(f"✅ Produto removido: {produto['nome']}")
    elif acao == "atualizar":
        if 0 <= indice < len(produtos_sorted):
            produto = produtos_sorted[indice]
            context.user_data['indice_update'] = produtos.index(produto)
            await query.message.edit_caption("✏️ Digite o novo preço de alerta para este produto:")
            return AGUARDAR_UPDATE

# --- Receber novo preço ---
async def receber_novo_preco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    usuario_id = update.message.chat_id
    indice = context.user_data.get('indice_update')
    produtos = usuarios_monitoramento.get(usuario_id, [])
    try:
        novo_preco = float(update.message.text)
        produtos[indice]['preco_alerta'] = novo_preco
        await update.message.reply_text(f"✅ Preço atualizado para R${novo_preco}")
    except ValueError:
        await update.message.reply_text("❌ Valor inválido. Digite apenas números.")
        return AGUARDAR_UPDATE
    return ConversationHandler.END

# --- Cancelar ---
async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    usuario_id = update.message.chat_id
    if usuario_id in usuarios_monitoramento:
        usuarios_monitoramento.pop(usuario_id)
        historico_precos.pop(usuario_id, None)
    await update.message.reply_text("❌ Monitoramento cancelado.")
    return ConversationHandler.END

# --- Setup do bot ---
app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
bot = app.bot

conv_handler = ConversationHandler(
    entry_points=[CommandHandler('add', add)],
    states={
        ESPERAR_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_url)],
        DEFINIR_PRECO: [MessageHandler(filters.TEXT & ~filters.COMMAND, definir_preco)],
        AGUARDAR_UPDATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receber_novo_preco)],
    },
    fallbacks=[CommandHandler('cancel', cancelar)]
)

app.add_handler(CommandHandler('start', start))
app.add_handler(conv_handler)
app.add_handler(CommandHandler('dashboard', dashboard))
app.add_handler(CallbackQueryHandler(botao_callback))

print("🤖 Bot Ultra Premium rodando...")
app.run_polling()