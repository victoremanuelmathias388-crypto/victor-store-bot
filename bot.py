import os, sqlite3, discord
from discord import app_commands
from discord.ext import commands
from discord.ui import View, Select, Button

TOKEN = os.getenv('DISCORD_TOKEN')
PIX_KEY = os.getenv('PIX_KEY', 'd3560940-c663-40f7-a578-2f77b62e07d2')
QR_PATH = os.getenv('PIX_QR_PATH', 'assets/pix_qr.jpg')
DB = 'store.db'

intents = discord.Intents.default()
bot = commands.Bot(command_prefix='!', intents=intents)

def db():
    con = sqlite3.connect(DB)
    con.execute('CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT NOT NULL, price REAL NOT NULL, stock TEXT DEFAULT "Disponível")')
    return con

def money(v): return f'R$ {v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')

def is_admin(interaction):
    return interaction.user.guild_permissions.administrator

class ApprovalView(View):
    def __init__(self, buyer_id):
        super().__init__(timeout=None)
        self.buyer_id = buyer_id

    @discord.ui.button(label='Aprovar pagamento', style=discord.ButtonStyle.success, emoji='✅')
    async def approve(self, interaction: discord.Interaction, button: Button):
        if not is_admin(interaction):
            return await interaction.response.send_message('Somente administradores podem confirmar pagamentos.', ephemeral=True)
        await interaction.response.send_message(f'Pagamento aprovado por {interaction.user.mention}. Combine a entrega com <@{self.buyer_id}>.')
        button.disabled = True
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)

    @discord.ui.button(label='Recusar pagamento', style=discord.ButtonStyle.danger, emoji='❌')
    async def reject(self, interaction: discord.Interaction, button: Button):
        if not is_admin(interaction):
            return await interaction.response.send_message('Somente administradores podem recusar pagamentos.', ephemeral=True)
        await interaction.response.send_message(f'Pagamento não confirmado. Fale com <@{self.buyer_id}> para orientar o cliente.')
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)

class ProductSelect(Select):
    def __init__(self, products):
        opts = [discord.SelectOption(label=p[1][:100], description=f'{money(p[3])} • {p[4]}'[:100], value=str(p[0])) for p in products[:25]]
        super().__init__(placeholder='Escolha um produto para comprar', min_values=1, max_values=1, options=opts)
        self.products = products

    async def callback(self, interaction: discord.Interaction):
        pid = int(self.values[0])
        product = next((p for p in self.products if p[0] == pid), None)
        if not product:
            return await interaction.response.send_message('Produto não encontrado. Atualize o catálogo.', ephemeral=True)
        guild = interaction.guild
        category = discord.utils.get(guild.categories, name='COMPRAS')
        if category is None:
            category = await guild.create_category('COMPRAS')
        overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False), interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True), guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)}
        channel = await guild.create_text_channel(f'compra-{interaction.user.name}'.lower()[:90], category=category, overwrites=overwrites)
        embed = discord.Embed(title='🛒 VICTOR STORE • NOVO PEDIDO', color=0x8B5CF6)
        embed.add_field(name='Produto', value=product[1], inline=False)
        embed.add_field(name='Descrição', value=product[2], inline=False)
        embed.add_field(name='Valor', value=money(product[3]), inline=True)
        embed.add_field(name='Cliente', value=interaction.user.mention, inline=True)
        embed.add_field(name='PIX copia e cola', value=f'```{PIX_KEY}```', inline=False)
        embed.set_footer(text='Após pagar, envie o comprovante neste canal. A confirmação é manual.')
        files = []
        if os.path.exists(QR_PATH):
            files.append(discord.File(QR_PATH, filename='pix_qr.jpg'))
            embed.set_image(url='attachment://pix_qr.jpg')
        await channel.send(content=interaction.user.mention, embed=embed, files=files)
        await channel.send('📎 Envie o comprovante do PIX aqui. Um administrador irá conferir e aprovar o pagamento.', view=ApprovalView(interaction.user.id))
        await interaction.response.send_message(f'Seu pedido foi aberto: {channel.mention}', ephemeral=True)

class StoreView(View):
    def __init__(self, products):
        super().__init__(timeout=300)
        self.add_item(ProductSelect(products))

@bot.event
async def on_ready():
    db().close()
    try:
        synced = await bot.tree.sync()
        print(f'Conectado como {bot.user}; {len(synced)} comandos sincronizados.')
    except Exception as e: print('Erro ao sincronizar:', e)

@bot.tree.command(name='loja', description='Publica o catálogo de produtos da VICTOR STORE')
async def loja(interaction: discord.Interaction):
    con = db(); products = con.execute('SELECT id,name,description,price,stock FROM products ORDER BY id DESC').fetchall(); con.close()
    if not products:
        return await interaction.response.send_message('Ainda não há produtos cadastrados. Um administrador pode usar /produto_adicionar.', ephemeral=True)
    embed = discord.Embed(title='🛍️ VICTOR STORE', description='Escolha seu produto no menu abaixo para abrir um pedido privado.', color=0x8B5CF6)
    for p in products[:10]: embed.add_field(name=f'{p[1]} — {money(p[3])}', value=f'{p[2]}\nEstoque: {p[4]}', inline=False)
    embed.set_footer(text='Pagamento via PIX • Envio de comprovante • Aprovação manual')
    await interaction.response.send_message(embed=embed, view=StoreView(products))

@bot.tree.command(name='produto_adicionar', description='Adiciona um produto ao catálogo (administradores)')
@app_commands.describe(nome='Nome do produto', descricao='Descrição', preco='Preço em reais', estoque='Ex.: Disponível')
async def produto_adicionar(interaction: discord.Interaction, nome: str, descricao: str, preco: float, estoque: str='Disponível'):
    if not is_admin(interaction): return await interaction.response.send_message('Apenas administradores.', ephemeral=True)
    if preco <= 0: return await interaction.response.send_message('O preço precisa ser maior que zero.', ephemeral=True)
    con = db(); con.execute('INSERT INTO products(name,description,price,stock) VALUES(?,?,?,?)', (nome,descricao,preco,estoque)); con.commit(); con.close()
    await interaction.response.send_message(f'✅ Produto **{nome}** adicionado por {money(preco)}.', ephemeral=True)

@bot.tree.command(name='produto_remover', description='Remove um produto pelo ID (administradores)')
@app_commands.describe(id_produto='ID do produto')
async def produto_remover(interaction: discord.Interaction, id_produto: int):
    if not is_admin(interaction): return await interaction.response.send_message('Apenas administradores.', ephemeral=True)
    con=db(); cur=con.execute('DELETE FROM products WHERE id=?',(id_produto,)); con.commit(); con.close()
    await interaction.response.send_message('Produto removido.' if cur.rowcount else 'Não encontrei esse ID.', ephemeral=True)

@bot.tree.command(name='produtos', description='Lista produtos e seus IDs (administradores)')
async def produtos(interaction: discord.Interaction):
    if not is_admin(interaction): return await interaction.response.send_message('Apenas administradores.', ephemeral=True)
    con=db(); rows=con.execute('SELECT id,name,price FROM products ORDER BY id').fetchall(); con.close()
    msg='\n'.join(f'`{r[0]}` • {r[1]} • {money(r[2])}' for r in rows) or 'Nenhum produto cadastrado.'
    await interaction.response.send_message(msg, ephemeral=True)

if not TOKEN:
    raise RuntimeError('Defina DISCORD_TOKEN nas variáveis de ambiente antes de iniciar o bot.')
bot.run(TOKEN)
