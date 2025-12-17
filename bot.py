import discord
from discord.ext import commands
from discord import app_commands
import asyncpg
import os
import asyncio
from datetime import datetime, timedelta
import re

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")

MODERATION_ROLES = [
    1449528543817236572,
    1449530353625600161,
    1449530447494381669,
    1449529073255841822,
    1449529146811224075
]

BAN_ROLES = [
    1449528543817236572,
    1449530353625600161,
    1449530447494381669
]

ADMIN_ROLE = 1449528543817236572

LOG_CHANNEL_ID = 1449540088802316459
WARN_BAN_CHANNEL_ID = 1449539632373956679

TICKET_CHANNEL_ID = 1450634623427154102
TICKET_CATEGORY_ID = 1449720250013585489

STATS_MEMBERS_CHANNEL = 1450613090495496192
STATS_BOTS_CHANNEL = 1450613113966690344
STATS_ONLINE_CHANNEL = 1450613139635699866

MALE_ROLE = 1449529685951250452
FEMALE_ROLE = 1449529749302018221

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)


def create_embed(title: str = None, description: str = None, color: discord.Color = discord.Color.from_rgb(255, 255, 255)):
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.utcnow()
    )
    return embed


def has_moderation_role():
    async def predicate(interaction: discord.Interaction):
        user_roles = [role.id for role in interaction.user.roles]
        return any(role_id in user_roles for role_id in MODERATION_ROLES)
    return app_commands.check(predicate)


def has_ban_role():
    async def predicate(interaction: discord.Interaction):
        user_roles = [role.id for role in interaction.user.roles]
        return any(role_id in user_roles for role_id in BAN_ROLES)
    return app_commands.check(predicate)


async def init_db():
    pool = await asyncpg.create_pool(os.getenv("DATABASE_URL"))
    
    async with pool.acquire() as conn:
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS warns (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                guild_id BIGINT NOT NULL,
                moderator_id BIGINT NOT NULL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT NOW()
            )
        ''')
        
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS user_levels (
                user_id BIGINT NOT NULL,
                guild_id BIGINT NOT NULL,
                xp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 0,
                messages INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, guild_id)
            )
        ''')
        
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS marriages (
                id SERIAL PRIMARY KEY,
                user1_id BIGINT NOT NULL,
                user2_id BIGINT NOT NULL,
                guild_id BIGINT NOT NULL,
                married_at TIMESTAMP DEFAULT NOW(),
                UNIQUE (user1_id, guild_id),
                UNIQUE (user2_id, guild_id)
            )
        ''')
        
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS mod_logs (
                id SERIAL PRIMARY KEY,
                action TEXT NOT NULL,
                user_id BIGINT NOT NULL,
                moderator_id BIGINT NOT NULL,
                guild_id BIGINT NOT NULL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT NOW()
            )
        ''')
        
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS tickets (
                id SERIAL PRIMARY KEY,
                channel_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                guild_id BIGINT NOT NULL,
                reporter_name TEXT,
                violator_name TEXT,
                violation TEXT,
                evidence TEXT,
                created_at TIMESTAMP DEFAULT NOW()
            )
        ''')
    
    return pool


async def log_action(pool, guild: discord.Guild, action: str, user: discord.Member, moderator: discord.Member, reason: str = None, duration: str = None):
    async with pool.acquire() as conn:
        await conn.execute('''
            INSERT INTO mod_logs (action, user_id, moderator_id, guild_id, reason)
            VALUES ($1, $2, $3, $4, $5)
        ''', action, user.id, moderator.id, guild.id, reason)
    
    log_channel = guild.get_channel(LOG_CHANNEL_ID)
    if log_channel:
        embed = create_embed(
            title=f"📋 {action.upper()}",
            description=f"**Пользователь:** {user.mention} ({user.id})\n**Модератор:** {moderator.mention}\n**Причина:** {reason or 'Не указана'}"
        )
        if duration:
            embed.add_field(name="Время", value=duration, inline=False)
        embed.set_thumbnail(url=user.display_avatar.url)
        await log_channel.send(embed=embed)


def parse_duration(duration_str: str) -> timedelta:
    pattern = r'(\d+)([smhd])'
    match = re.match(pattern, duration_str.lower())
    if not match:
        return None
    
    value = int(match.group(1))
    unit = match.group(2)
    
    if unit == 's':
        return timedelta(seconds=value)
    elif unit == 'm':
        return timedelta(minutes=value)
    elif unit == 'h':
        return timedelta(hours=value)
    elif unit == 'd':
        return timedelta(days=value)
    return None


class BanConfirmView(discord.ui.View):
    def __init__(self, user: discord.Member, moderator: discord.Member, pool, warn_id: int):
        super().__init__(timeout=None)
        self.user = user
        self.moderator = moderator
        self.pool = pool
        self.warn_id = warn_id
    
    @discord.ui.button(label="✅ Забанить", style=discord.ButtonStyle.danger, custom_id="confirm_ban")
    async def confirm_ban(self, interaction: discord.Interaction, button: discord.ui.Button):
        if ADMIN_ROLE not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("У вас нет прав для этого действия!", ephemeral=True)
            return
        
        try:
            await self.user.ban(reason="3/3 варна - бан подтвержден")
            embed = create_embed(
                title="🔨 Бан подтвержден",
                description=f"**{self.user}** был забанен.\n**Причина:** 3/3 варна\n**Подтвердил:** {interaction.user.mention}"
            )
            await interaction.response.edit_message(embed=embed, view=None)
            await log_action(self.pool, interaction.guild, "BAN", self.user, interaction.user, "3/3 варна - бан подтвержден")
        except Exception as e:
            await interaction.response.send_message(f"Ошибка при бане: {e}", ephemeral=True)
    
    @discord.ui.button(label="❌ Отменить", style=discord.ButtonStyle.secondary, custom_id="cancel_ban")
    async def cancel_ban(self, interaction: discord.Interaction, button: discord.ui.Button):
        if ADMIN_ROLE not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("У вас нет прав для этого действия!", ephemeral=True)
            return
        
        async with self.pool.acquire() as conn:
            await conn.execute('DELETE FROM warns WHERE id = $1', self.warn_id)
        
        embed = create_embed(
            title="❌ Бан отменен",
            description=f"Бан **{self.user}** отменен.\n**Решение принял:** {interaction.user.mention}\n1 варн снят с модератора."
        )
        await interaction.response.edit_message(embed=embed, view=None)


class MarriageView(discord.ui.View):
    def __init__(self, proposer: discord.Member, target: discord.Member, pool):
        super().__init__(timeout=60)
        self.proposer = proposer
        self.target = target
        self.pool = pool
    
    @discord.ui.button(label="💕 Согласиться", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target.id:
            await interaction.response.send_message("Это предложение не для вас!", ephemeral=True)
            return
        
        async with self.pool.acquire() as conn:
            existing = await conn.fetchrow(
                'SELECT * FROM marriages WHERE (user1_id = $1 OR user2_id = $1) AND guild_id = $2',
                self.target.id, interaction.guild.id
            )
            if existing:
                await interaction.response.send_message("Вы уже состоите в браке!", ephemeral=True)
                return
            
            await conn.execute('''
                INSERT INTO marriages (user1_id, user2_id, guild_id)
                VALUES ($1, $2, $3)
            ''', self.proposer.id, self.target.id, interaction.guild.id)
        
        embed = create_embed(
            title="💒 Свадьба!",
            description=f"🎉 **{self.proposer.display_name}** и **{self.target.display_name}** теперь в браке! 💕"
        )
        embed.set_image(url="https://media.giphy.com/media/l0MYt5jPR6QX5pnqM/giphy.gif")
        await interaction.response.edit_message(embed=embed, view=None)
    
    @discord.ui.button(label="💔 Отказать", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target.id:
            await interaction.response.send_message("Это предложение не для вас!", ephemeral=True)
            return
        
        embed = create_embed(
            title="💔 Отказ",
            description=f"**{self.target.display_name}** отказал(а) **{self.proposer.display_name}** 😢"
        )
        await interaction.response.edit_message(embed=embed, view=None)


class TicketModal(discord.ui.Modal, title="📝 Создать жалобу"):
    reporter_name = discord.ui.TextInput(
        label="Ваше имя",
        placeholder="Введите ваше имя...",
        required=True,
        max_length=100
    )
    violator_name = discord.ui.TextInput(
        label="Имя нарушителя",
        placeholder="Введите имя нарушителя...",
        required=True,
        max_length=100
    )
    violation = discord.ui.TextInput(
        label="Что нарушил",
        placeholder="Опишите нарушение...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000
    )
    evidence = discord.ui.TextInput(
        label="Доказательства",
        placeholder="Ссылки на скриншоты, видео и т.д...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000
    )
    
    async def on_submit(self, interaction: discord.Interaction):
        category = interaction.guild.get_channel(TICKET_CATEGORY_ID)
        if not category:
            await interaction.response.send_message("Категория для тикетов не найдена!", ephemeral=True)
            return
        
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
        }
        
        for role_id in MODERATION_ROLES:
            role = interaction.guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        
        ticket_channel = await interaction.guild.create_text_channel(
            name=f"тикет-{interaction.user.name}",
            category=category,
            overwrites=overwrites
        )
        
        async with bot.pool.acquire() as conn:
            await conn.execute('''
                INSERT INTO tickets (channel_id, user_id, guild_id, reporter_name, violator_name, violation, evidence)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
            ''', ticket_channel.id, interaction.user.id, interaction.guild.id, 
                str(self.reporter_name), str(self.violator_name), str(self.violation), str(self.evidence))
        
        embed = create_embed(
            title="📋 Новая жалоба",
            description=f"**Жалоба от:** {interaction.user.mention}"
        )
        embed.add_field(name="👤 Имя заявителя", value=str(self.reporter_name), inline=True)
        embed.add_field(name="🚨 Нарушитель", value=str(self.violator_name), inline=True)
        embed.add_field(name="📝 Нарушение", value=str(self.violation), inline=False)
        embed.add_field(name="📎 Доказательства", value=str(self.evidence), inline=False)
        embed.set_footer(text="Для закрытия тикета используйте !closeticket")
        
        await ticket_channel.send(embed=embed)
        await interaction.response.send_message(f"Тикет создан: {ticket_channel.mention}", ephemeral=True)


class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    
    @discord.ui.button(label="📝 Создать жалобу", style=discord.ButtonStyle.primary, custom_id="create_ticket")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TicketModal())


class HelpView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
    
    @discord.ui.button(label="📊 Статистика", style=discord.ButtonStyle.secondary, emoji="📊")
    async def stats_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = create_embed(
            title="📊 Команды статистики",
            description="Команды для просмотра статистики"
        )
        embed.add_field(name="!статистика", value="Показать свою статистику", inline=False)
        embed.add_field(name="!статистика @пользователь", value="Показать статистику другого пользователя", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)
    
    @discord.ui.button(label="💕 Браки", style=discord.ButtonStyle.secondary, emoji="💕")
    async def marriage_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = create_embed(
            title="💕 Команды браков",
            description="Команды для системы браков"
        )
        embed.add_field(name="!жениться @пользователь", value="Предложить брак (нужна роль парня/девушки)", inline=False)
        embed.add_field(name="!свадьба", value="Список всех браков на сервере", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)
    
    @discord.ui.button(label="📈 Уровни", style=discord.ButtonStyle.secondary, emoji="📈")
    async def levels_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = create_embed(
            title="📈 Система уровней",
            description="Как работает система уровней"
        )
        embed.add_field(name="Получение уровней", value="За каждые 15 сообщений вы получаете 1 уровень", inline=False)
        embed.add_field(name="Просмотр уровня", value="Используйте !статистика чтобы увидеть свой уровень", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)
    
    @discord.ui.button(label="🎫 Тикеты", style=discord.ButtonStyle.secondary, emoji="🎫")
    async def tickets_help(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = create_embed(
            title="🎫 Система тикетов",
            description="Как создать жалобу"
        )
        embed.add_field(name="Создание жалобы", value="Перейдите в канал тикетов и нажмите кнопку 'Создать жалобу'", inline=False)
        embed.add_field(name="Заполните форму", value="Укажите ваше имя, имя нарушителя, описание нарушения и доказательства", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)
    
    @discord.ui.button(label="🏠 Главная", style=discord.ButtonStyle.success, emoji="🏠")
    async def home(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = create_embed(
            title="📚 Помощь по командам",
            description="Добро пожаловать в меню помощи!\nВыберите категорию ниже для получения информации о командах."
        )
        embed.add_field(name="📊 Статистика", value="Команды просмотра статистики", inline=True)
        embed.add_field(name="💕 Браки", value="Система браков на сервере", inline=True)
        embed.add_field(name="📈 Уровни", value="Система уровней", inline=True)
        embed.add_field(name="🎫 Тикеты", value="Создание жалоб", inline=True)
        await interaction.response.edit_message(embed=embed, view=self)


async def update_stats_channels():
    await bot.wait_until_ready()
    while not bot.is_closed():
        for guild in bot.guilds:
            members_channel = guild.get_channel(STATS_MEMBERS_CHANNEL)
            bots_channel = guild.get_channel(STATS_BOTS_CHANNEL)
            online_channel = guild.get_channel(STATS_ONLINE_CHANNEL)
            
            members = [m for m in guild.members if not m.bot]
            bots = [m for m in guild.members if m.bot]
            online = [m for m in guild.members if m.status != discord.Status.offline and not m.bot]
            
            try:
                if members_channel:
                    await members_channel.edit(name=f"👥 Участников: {len(members)}")
                if bots_channel:
                    await bots_channel.edit(name=f"🤖 Ботов: {len(bots)}")
                if online_channel:
                    await online_channel.edit(name=f"🟢 Онлайн: {len(online)}")
            except Exception as e:
                print(f"Ошибка обновления статистики: {e}")
        
        await asyncio.sleep(300)


async def setup_ticket_panel():
    await bot.wait_until_ready()
    await asyncio.sleep(2)
    
    for guild in bot.guilds:
        ticket_channel = guild.get_channel(TICKET_CHANNEL_ID)
        if ticket_channel:
            async for message in ticket_channel.history(limit=10):
                if message.author == bot.user:
                    return
            
            embed = create_embed(
                title="🎫 Система жалоб",
                description="Нажмите на кнопку ниже, чтобы создать жалобу на нарушителя.\n\nВам нужно будет заполнить:\n• Ваше имя\n• Имя нарушителя\n• Что нарушил\n• Доказательства"
            )
            view = TicketView()
            await ticket_channel.send(embed=embed, view=view)


@bot.event
async def on_ready():
    bot.pool = await init_db()
    bot.add_view(TicketView())
    await bot.tree.sync()
    print(f"Бот {bot.user} запущен!")
    
    bot.loop.create_task(update_stats_channels())
    bot.loop.create_task(setup_ticket_panel())


@bot.tree.command(name="mute", description="Замьютить пользователя")
@app_commands.describe(member="Кого замьютить", duration="Время (например: 10m, 1h, 1d)", reason="Причина")
@has_moderation_role()
async def mute(interaction: discord.Interaction, member: discord.Member, duration: str, reason: str = None):
    time_delta = parse_duration(duration)
    if not time_delta:
        await interaction.response.send_message("Неверный формат времени! Используйте: 10s, 10m, 1h, 1d", ephemeral=True)
        return
    
    try:
        await member.timeout(time_delta, reason=reason)
        embed = create_embed(
            title="🔇 Мут",
            description=f"**{member.mention}** был замьючен\n**Время:** {duration}\n**Причина:** {reason or 'Не указана'}\n**Модератор:** {interaction.user.mention}"
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)
        await log_action(bot.pool, interaction.guild, "MUTE", member, interaction.user, reason, duration)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {e}", ephemeral=True)


@bot.tree.command(name="unmute", description="Размьютить пользователя")
@app_commands.describe(member="Кого размьютить")
@has_moderation_role()
async def unmute(interaction: discord.Interaction, member: discord.Member):
    try:
        await member.timeout(None)
        embed = create_embed(
            title="🔊 Размут",
            description=f"**{member.mention}** был размьючен\n**Модератор:** {interaction.user.mention}"
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)
        await log_action(bot.pool, interaction.guild, "UNMUTE", member, interaction.user)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {e}", ephemeral=True)


@bot.tree.command(name="warn", description="Выдать варн пользователю")
@app_commands.describe(member="Кому выдать варн", reason="Причина")
@has_moderation_role()
async def warn(interaction: discord.Interaction, member: discord.Member, reason: str = None):
    async with bot.pool.acquire() as conn:
        result = await conn.fetchrow('''
            INSERT INTO warns (user_id, guild_id, moderator_id, reason)
            VALUES ($1, $2, $3, $4)
            RETURNING id
        ''', member.id, interaction.guild.id, interaction.user.id, reason)
        warn_id = result['id']
        
        warn_count = await conn.fetchval(
            'SELECT COUNT(*) FROM warns WHERE user_id = $1 AND guild_id = $2',
            member.id, interaction.guild.id
        )
    
    embed = create_embed(
        title="⚠️ Варн",
        description=f"**{member.mention}** получил варн\n**Причина:** {reason or 'Не указана'}\n**Варнов:** {warn_count}/3\n**Модератор:** {interaction.user.mention}"
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    await interaction.response.send_message(embed=embed)
    await log_action(bot.pool, interaction.guild, "WARN", member, interaction.user, reason)
    
    if warn_count >= 3:
        warn_channel = interaction.guild.get_channel(WARN_BAN_CHANNEL_ID)
        if warn_channel:
            ban_embed = create_embed(
                title="🚨 3/3 Варна!",
                description=f"**{member.mention}** получил 3/3 варна!\n\n**Требуется решение администратора:**\nЗабанить или отменить последний варн?"
            )
            ban_embed.set_thumbnail(url=member.display_avatar.url)
            view = BanConfirmView(member, interaction.user, bot.pool, warn_id)
            await warn_channel.send(embed=ban_embed, view=view)


@bot.tree.command(name="unwarn", description="Снять варн с пользователя")
@app_commands.describe(member="С кого снять варн")
@has_moderation_role()
async def unwarn(interaction: discord.Interaction, member: discord.Member):
    async with bot.pool.acquire() as conn:
        result = await conn.fetchrow('''
            DELETE FROM warns WHERE id = (
                SELECT id FROM warns WHERE user_id = $1 AND guild_id = $2 ORDER BY created_at DESC LIMIT 1
            ) RETURNING id
        ''', member.id, interaction.guild.id)
        
        if not result:
            await interaction.response.send_message("У этого пользователя нет варнов!", ephemeral=True)
            return
        
        warn_count = await conn.fetchval(
            'SELECT COUNT(*) FROM warns WHERE user_id = $1 AND guild_id = $2',
            member.id, interaction.guild.id
        )
    
    embed = create_embed(
        title="✅ Варн снят",
        description=f"С **{member.mention}** снят варн\n**Варнов осталось:** {warn_count}/3\n**Модератор:** {interaction.user.mention}"
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    await interaction.response.send_message(embed=embed)
    await log_action(bot.pool, interaction.guild, "UNWARN", member, interaction.user)


@bot.tree.command(name="clear", description="Очистить сообщения в чате")
@app_commands.describe(amount="Количество сообщений для удаления")
@has_moderation_role()
async def clear(interaction: discord.Interaction, amount: int):
    if amount < 1 or amount > 100:
        await interaction.response.send_message("Количество должно быть от 1 до 100!", ephemeral=True)
        return
    
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    
    embed = create_embed(
        title="🧹 Очистка",
        description=f"Удалено **{len(deleted)}** сообщений\n**Модератор:** {interaction.user.mention}"
    )
    await interaction.followup.send(embed=embed, ephemeral=True)
    await log_action(bot.pool, interaction.guild, "CLEAR", interaction.user, interaction.user, f"Удалено {len(deleted)} сообщений")


@bot.tree.command(name="ban", description="Забанить пользователя")
@app_commands.describe(member="Кого забанить", reason="Причина")
@has_ban_role()
async def ban(interaction: discord.Interaction, member: discord.Member, reason: str = None):
    try:
        await member.ban(reason=reason)
        embed = create_embed(
            title="🔨 Бан",
            description=f"**{member}** был забанен\n**Причина:** {reason or 'Не указана'}\n**Модератор:** {interaction.user.mention}"
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)
        await log_action(bot.pool, interaction.guild, "BAN", member, interaction.user, reason)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {e}", ephemeral=True)


@bot.tree.command(name="unban", description="Разбанить пользователя")
@app_commands.describe(user_id="ID пользователя для разбана")
@has_ban_role()
async def unban(interaction: discord.Interaction, user_id: str):
    try:
        user = await bot.fetch_user(int(user_id))
        await interaction.guild.unban(user)
        embed = create_embed(
            title="✅ Разбан",
            description=f"**{user}** был разбанен\n**Модератор:** {interaction.user.mention}"
        )
        await interaction.response.send_message(embed=embed)
        
        async with bot.pool.acquire() as conn:
            await conn.execute('''
                INSERT INTO mod_logs (action, user_id, moderator_id, guild_id, reason)
                VALUES ($1, $2, $3, $4, $5)
            ''', "UNBAN", user.id, interaction.user.id, interaction.guild.id, None)
    except ValueError:
        await interaction.response.send_message("Неверный ID пользователя!", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {e}", ephemeral=True)


def has_admin_role():
    async def predicate(interaction: discord.Interaction):
        return ADMIN_ROLE in [role.id for role in interaction.user.roles]
    return app_commands.check(predicate)


@bot.tree.command(name="warns", description="Посмотреть варны пользователя")
@app_commands.describe(member="Чьи варны посмотреть")
@has_admin_role()
async def warns(interaction: discord.Interaction, member: discord.Member):
    async with bot.pool.acquire() as conn:
        warns_list = await conn.fetch(
            'SELECT id, reason, moderator_id, created_at FROM warns WHERE user_id = $1 AND guild_id = $2 ORDER BY created_at DESC',
            member.id, interaction.guild.id
        )
    
    embed = create_embed(
        title=f"⚠️ Варны {member.display_name}",
        description=f"Всего варнов: **{len(warns_list)}/3**"
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    
    if warns_list:
        for i, w in enumerate(warns_list, 1):
            moderator = interaction.guild.get_member(w['moderator_id'])
            mod_name = moderator.display_name if moderator else "Неизвестно"
            embed.add_field(
                name=f"Варн #{i}",
                value=f"**Причина:** {w['reason'] or 'Не указана'}\n**Модератор:** {mod_name}\n**Дата:** <t:{int(w['created_at'].timestamp())}:D>",
                inline=False
            )
    else:
        embed.add_field(name="Нет варнов", value="У этого пользователя нет варнов", inline=False)
    
    await interaction.response.send_message(embed=embed)


@warns.error
async def warns_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("У вас нет прав для использования этой команды!", ephemeral=True)


@bot.event
async def on_message(message):
    if message.author.bot:
        return
    
    if not message.guild:
        return
    
    await bot.process_commands(message)
    
    if not hasattr(bot, 'pool') or bot.pool is None:
        return
    
    async with bot.pool.acquire() as conn:
        result = await conn.fetchrow(
            'SELECT xp, level, messages FROM user_levels WHERE user_id = $1 AND guild_id = $2',
            message.author.id, message.guild.id
        )
        
        if result:
            new_xp = result['xp'] + 1
            new_messages = result['messages'] + 1
            new_level = new_messages // 15
            
            await conn.execute('''
                UPDATE user_levels SET xp = $1, level = $2, messages = $3
                WHERE user_id = $4 AND guild_id = $5
            ''', new_xp, new_level, new_messages, message.author.id, message.guild.id)
            
            if new_level > result['level']:
                embed = create_embed(
                    title="🎉 Новый уровень!",
                    description=f"**{message.author.mention}** достиг **{new_level}** уровня!"
                )
                await message.channel.send(embed=embed)
        else:
            await conn.execute('''
                INSERT INTO user_levels (user_id, guild_id, xp, level, messages)
                VALUES ($1, $2, 1, 0, 1)
            ''', message.author.id, message.guild.id)


@bot.command(name="статистика")
async def stats(ctx, member: discord.Member = None):
    member = member or ctx.author
    
    async with bot.pool.acquire() as conn:
        level_data = await conn.fetchrow(
            'SELECT xp, level, messages FROM user_levels WHERE user_id = $1 AND guild_id = $2',
            member.id, ctx.guild.id
        )
        
        warn_count = await conn.fetchval(
            'SELECT COUNT(*) FROM warns WHERE user_id = $1 AND guild_id = $2',
            member.id, ctx.guild.id
        )
        
        marriage = await conn.fetchrow('''
            SELECT user1_id, user2_id, married_at FROM marriages 
            WHERE (user1_id = $1 OR user2_id = $1) AND guild_id = $2
        ''', member.id, ctx.guild.id)
    
    embed = create_embed(title=f"📊 Статистика {member.display_name}")
    embed.set_thumbnail(url=member.display_avatar.url)
    
    embed.add_field(
        name="📅 Аккаунт создан",
        value=f"<t:{int(member.created_at.timestamp())}:D>",
        inline=True
    )
    embed.add_field(
        name="📥 Присоединился",
        value=f"<t:{int(member.joined_at.timestamp())}:D>",
        inline=True
    )
    
    if level_data:
        embed.add_field(
            name="📈 Уровень",
            value=f"**{level_data['level']}** ({level_data['messages']} сообщений)",
            inline=True
        )
    else:
        embed.add_field(name="📈 Уровень", value="0", inline=True)
    
    embed.add_field(name="⚠️ Варнов", value=f"{warn_count}/3", inline=True)
    
    if marriage:
        partner_id = marriage['user1_id'] if marriage['user2_id'] == member.id else marriage['user2_id']
        partner = ctx.guild.get_member(partner_id)
        embed.add_field(
            name="💕 В браке с",
            value=f"{partner.mention if partner else 'Неизвестно'}\nС <t:{int(marriage['married_at'].timestamp())}:D>",
            inline=True
        )
    
    await ctx.send(embed=embed)


@bot.command(name="жениться")
async def marry(ctx, member: discord.Member):
    if member.id == ctx.author.id:
        await ctx.send("Вы не можете жениться на себе!")
        return
    
    if member.bot:
        await ctx.send("Вы не можете жениться на боте!")
        return
    
    author_roles = [role.id for role in ctx.author.roles]
    target_roles = [role.id for role in member.roles]
    
    author_is_male = MALE_ROLE in author_roles
    author_is_female = FEMALE_ROLE in author_roles
    target_is_male = MALE_ROLE in target_roles
    target_is_female = FEMALE_ROLE in target_roles
    
    if not (author_is_male or author_is_female):
        embed = create_embed(
            title="❌ Ошибка",
            description="У вас должна быть роль парня или девушки для заключения брака!"
        )
        await ctx.send(embed=embed)
        return
    
    if not (target_is_male or target_is_female):
        embed = create_embed(
            title="❌ Ошибка",
            description="У этого человека должна быть роль парня или девушки для заключения брака!"
        )
        await ctx.send(embed=embed)
        return
    
    if (author_is_male and target_is_male) or (author_is_female and target_is_female):
        embed = create_embed(
            title="❌ Ошибка",
            description="Для брака нужны один парень и одна девушка!"
        )
        await ctx.send(embed=embed)
        return
    
    async with bot.pool.acquire() as conn:
        existing = await conn.fetchrow(
            'SELECT * FROM marriages WHERE (user1_id = $1 OR user2_id = $1) AND guild_id = $2',
            ctx.author.id, ctx.guild.id
        )
        if existing:
            await ctx.send("Вы уже состоите в браке!")
            return
        
        target_marriage = await conn.fetchrow(
            'SELECT * FROM marriages WHERE (user1_id = $1 OR user2_id = $1) AND guild_id = $2',
            member.id, ctx.guild.id
        )
        if target_marriage:
            await ctx.send("Этот человек уже состоит в браке!")
            return
    
    embed = create_embed(
        title="💍 Предложение руки и сердца!",
        description=f"**{ctx.author.display_name}** предлагает **{member.display_name}** пожениться!\n\n{member.mention}, примите решение:"
    )
    embed.set_thumbnail(url=ctx.author.display_avatar.url)
    
    view = MarriageView(ctx.author, member, bot.pool)
    await ctx.send(embed=embed, view=view)


@bot.command(name="свадьба")
async def wedding_list(ctx):
    async with bot.pool.acquire() as conn:
        marriages = await conn.fetch(
            'SELECT user1_id, user2_id, married_at FROM marriages WHERE guild_id = $1 ORDER BY married_at DESC',
            ctx.guild.id
        )
    
    embed = create_embed(
        title="💒 Браки на сервере",
        description=f"Всего браков: **{len(marriages)}**"
    )
    
    if marriages:
        for m in marriages[:10]:
            user1 = ctx.guild.get_member(m['user1_id'])
            user2 = ctx.guild.get_member(m['user2_id'])
            days = (datetime.utcnow() - m['married_at']).days
            
            user1_name = user1.display_name if user1 else "Неизвестно"
            user2_name = user2.display_name if user2 else "Неизвестно"
            
            embed.add_field(
                name=f"💕 {user1_name} & {user2_name}",
                value=f"В браке: **{days}** дней\nС <t:{int(m['married_at'].timestamp())}:D>",
                inline=False
            )
    else:
        embed.add_field(name="Пусто", value="На сервере пока нет браков", inline=False)
    
    await ctx.send(embed=embed)


@bot.command(name="хелп")
async def help_command(ctx):
    embed = create_embed(
        title="📚 Помощь по командам",
        description="Добро пожаловать в меню помощи!\nВыберите категорию ниже для получения информации о командах."
    )
    embed.add_field(name="📊 Статистика", value="Команды просмотра статистики", inline=True)
    embed.add_field(name="💕 Браки", value="Система браков на сервере", inline=True)
    embed.add_field(name="📈 Уровни", value="Система уровней", inline=True)
    embed.add_field(name="🎫 Тикеты", value="Создание жалоб", inline=True)
    
    view = HelpView()
    await ctx.send(embed=embed, view=view)


@bot.command(name="closeticket")
async def close_ticket(ctx):
    user_roles = [role.id for role in ctx.author.roles]
    if not any(role_id in user_roles for role_id in MODERATION_ROLES):
        await ctx.send("У вас нет прав для закрытия тикета!", delete_after=5)
        return
    
    async with bot.pool.acquire() as conn:
        ticket = await conn.fetchrow(
            'SELECT * FROM tickets WHERE channel_id = $1',
            ctx.channel.id
        )
        
        if not ticket:
            await ctx.send("Этот канал не является тикетом!", delete_after=5)
            return
        
        await conn.execute('DELETE FROM tickets WHERE channel_id = $1', ctx.channel.id)
    
    embed = create_embed(
        title="🔒 Тикет закрыт",
        description=f"Тикет будет удален через 5 секунд...\n**Закрыл:** {ctx.author.mention}"
    )
    await ctx.send(embed=embed)
    await asyncio.sleep(5)
    await ctx.channel.delete()


@mute.error
@unmute.error
@warn.error
@unwarn.error
@clear.error
async def moderation_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("У вас нет прав для использования этой команды!", ephemeral=True)
    else:
        await interaction.response.send_message(f"Произошла ошибка: {error}", ephemeral=True)


@ban.error
@unban.error
async def ban_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("У вас нет прав для использования этой команды!", ephemeral=True)
    else:
        await interaction.response.send_message(f"Произошла ошибка: {error}", ephemeral=True)


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("Ошибка: Токен Discord не найден! Установите переменную DISCORD_TOKEN")
    else:
        bot.run(DISCORD_TOKEN)
