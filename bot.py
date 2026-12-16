import os
import re
import secrets
import string
import logging
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from database import Database

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0") or 0)
DB_PATH = os.getenv("DB_PATH", "org_lunar.sqlite3")
BRAND = os.getenv("BOT_NAME", "ORG LUNAR • FILAS")

if not TOKEN:
    raise RuntimeError("Configure DISCORD_TOKEN no arquivo .env")
if not OWNER_ID:
    raise RuntimeError("Configure OWNER_ID com seu ID do Discord no arquivo .env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
log = logging.getLogger("org-lunar")
db = Database(DB_PATH)

INTENTS = discord.Intents.default()
INTENTS.guilds = True
INTENTS.members = True
INTENTS.message_content = False

bot = commands.Bot(command_prefix="!", intents=INTENTS)


def is_owner(interaction: discord.Interaction) -> bool:
    return interaction.user.id == OWNER_ID or interaction.user.id == interaction.guild.owner_id


def make_embed(title: str, description: str, color: int = 0x8B4DCE) -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=color)
    e.set_footer(text=BRAND)
    return e


def money(value: float) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def duration_to_seconds(raw: str) -> int:
    m = re.fullmatch(r"\s*(\d+)\s*(m|min|minuto|minutos|h|hora|horas|d|dia|dias)\s*", raw.lower())
    if not m:
        raise ValueError("Use duração como 1m, 2h, 30m ou 30d.")
    n = int(m.group(1))
    unit = m.group(2)
    factor = 60 if unit in ("m", "min", "minuto", "minutos") else 3600 if unit in ("h", "hora", "horas") else 86400
    seconds = n * factor
    if seconds < 60 or seconds > 365 * 86400:
        raise ValueError("A duração deve ficar entre 1 minuto e 365 dias.")
    return seconds


async def send_log(guild: discord.Guild, kind: str, text: str):
    channel_id = db.get_setting(guild.id, f"log_{kind}")
    channel = guild.get_channel(int(channel_id)) if channel_id else None
    if channel:
        try:
            await channel.send(embed=make_embed(f"📋 LOG • {kind.upper()}", text, 0x5865F2))
        except discord.Forbidden:
            log.warning("Sem permissão para enviar log %s no servidor %s", kind, guild.id)


async def safe_defer(interaction: discord.Interaction, ephemeral=True):
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=ephemeral)


class RebuildConfirmView(discord.ui.View):
    def __init__(self, guild: discord.Guild, requester_id: int):
        super().__init__(timeout=45)
        self.guild = guild
        self.requester_id = requester_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.requester_id or not is_owner(interaction):
            await interaction.response.send_message("Somente quem iniciou e é dono do servidor pode confirmar.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="SIM, REMONTAR", style=discord.ButtonStyle.danger, emoji="⚠️")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content="Remontagem iniciada. Isso pode levar alguns instantes…",
            embed=None, view=None
        )
        guild = self.guild
        # O bot nunca apaga cargos, membros ou configurações de integração.
        # A remoção de canais só acontece após confirmação explícita do dono.
        for channel in list(guild.channels):
            try:
                await channel.delete(reason=f"Remontagem solicitada pelo dono {interaction.user.id}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                log.warning("Não foi possível apagar canal %s: %s", channel.id, exc)
        await create_server_layout(guild)
        await send_log(guild, "bot", f"🧱 Estrutura do servidor remontada por {interaction.user.mention}.")
        try:
            await interaction.followup.send("✅ Estrutura recriada. Confira as permissões e configure os canais de fila/log.", ephemeral=True)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Remontagem cancelada. Nenhum canal foi apagado.", embed=None, view=None)


SERVER_LAYOUT = [
    ("📌・INÍCIO", [
        ("🎮・como-jogar", "text"), ("🖥️・como-compartilha", "text"),
        ("📨・convites", "text"), ("⚠️・avisos", "text"), ("🎁・ap-gratis", "text")
    ]),
    ("🎫・ATENDIMENTO", [
        ("🎟️・ticket", "text"), ("🆘・suporte", "text"), ("💸・reembolso", "text"),
        ("💼・vagas-mediador", "text"), ("🎁・receber-evento", "text")
    ]),
    ("🏆・COMUNIDADE", [
        ("🛒・loja-coins", "text"), ("🏆・ranking", "text"), ("📜・regras", "text"),
        ("💼・regras-x1", "text"), ("📣・divulgação", "text")
    ]),
    ("🎯・FILAS MOBILE", [
        ("👽・1x1-mobile", "text"), ("👽・2x2-mobile", "text"),
        ("👽・3x3-mobile", "text"), ("👽・4x4-mobile", "text")
    ]),
    ("🖥️・FILAS EMULADOR", [
        ("👽・1x1-emu", "text"), ("👽・2x2-emu", "text"),
        ("👽・3x3-emu", "text"), ("👽・4x4-emu", "text")
    ]),
    ("🌗・FILAS MISTO", [
        ("👽・2x2-misto", "text"), ("👽・3x3-misto", "text"),
        ("👽・4x4-misto", "text")
    ]),
    ("💔・1 DE VIDA", [
        ("💔・1x1-1devida", "text"), ("💔・2x2-1devida", "text"),
        ("💔・3x3-1devida", "text"), ("💔・4x4-1devida", "text")
    ]),
    ("📡・STREAMER", [
        ("🕹️・ao-vivo", "text"), ("🎥・clips", "text")
    ]),
    ("🔒・LUNAS SECURITY", [
        ("📜・regras-analise", "staff"), ("🚫・exposed", "staff"),
        ("📓・blacklist", "staff"), ("🧾・log-bot", "staff"),
        ("💳・log-pix", "staff"), ("🎫・log-ticket", "staff"),
        ("⚔️・log-fila", "staff"), ("🛡️・mediador", "staff"),
        ("🧪・analista", "staff"), ("👑・donos", "owner")
    ])
]


async def create_server_layout(guild: discord.Guild):
    everyone = guild.default_role
    owner = guild.get_member(OWNER_ID) or guild.owner
    staff_roles = [
        r for r in guild.roles
        if any(word in r.name.lower() for word in ("dono", "adm", "admin", "aux", "mediador", "analista", "staff"))
    ]
    for category_name, channels in SERVER_LAYOUT:
        is_staff_category = "SECURITY" in category_name
        overwrites = None
        if is_staff_category:
            overwrites = {everyone: discord.PermissionOverwrite(view_channel=False)}
            if owner:
                overwrites[owner] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
            for role in staff_roles:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        category = await guild.create_category(category_name, overwrites=overwrites, reason="Auto Servidor ORG LUNAR")
        for channel_name, access in channels:
            channel_overwrites = None
            if access in ("staff", "owner"):
                channel_overwrites = {everyone: discord.PermissionOverwrite(view_channel=False)}
                if owner:
                    channel_overwrites[owner] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
                if access == "staff":
                    for role in staff_roles:
                        channel_overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
            await guild.create_text_channel(
                channel_name, category=category, overwrites=channel_overwrites,
                reason="Auto Servidor ORG LUNAR"
            )


class ConfigView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=180)
        self.guild = guild

    async def interaction_check(self, interaction):
        if not is_owner(interaction):
            await interaction.response.send_message("Esse painel é exclusivo do dono.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Auto Servidor", style=discord.ButtonStyle.danger, emoji="🧱", row=0)
    async def auto_server(self, interaction: discord.Interaction, button: discord.ui.Button):
        e = make_embed(
            "⚠️ Confirmar remontagem",
            "Isso **apagará todos os canais e categorias** deste servidor e criará a estrutura ORG LUNAR.\n\n"
            "Cargos, membros e integrações não serão apagados. Faça backup antes. Esta ação não pode ser desfeita."
        )
        await interaction.response.send_message(
            embed=e, view=RebuildConfirmView(self.guild, interaction.user.id), ephemeral=True
        )

    @discord.ui.button(label="Auto Fila + Logs", style=discord.ButtonStyle.success, emoji="⚙️", row=0)
    async def auto_queue_logs(self, interaction: discord.Interaction, button: discord.ui.Button):
        found = await configure_detected_channels(self.guild)
        msg = "✅ Configuração automática concluída.\n" if found else "⚠️ Não encontrei canais suficientes.\n"
        msg += "\n".join(found) if found else "Use os seletores abaixo para vincular os canais manualmente."
        await interaction.response.send_message(msg, view=ChannelSetupView(self.guild), ephemeral=True)

    @discord.ui.button(label="Escolher filas", style=discord.ButtonStyle.primary, emoji="🎯", row=1)
    async def choose_queues(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "Selecione um canal de texto para publicar o painel de filas:",
            view=QueueChannelSelectView(self.guild), ephemeral=True
        )

    @discord.ui.button(label="Status da configuração", style=discord.ButtonStyle.secondary, emoji="📊", row=1)
    async def status(self, interaction: discord.Interaction, button: discord.ui.Button):
        keys = ["queue_channel", "log_bot", "log_pix", "log_ticket", "log_fila", "staff_role"]
        lines = []
        for key in keys:
            val = db.get_setting(self.guild.id, key)
            channel = self.guild.get_channel(int(val)) if val and key != "staff_role" else None
            role = self.guild.get_role(int(val)) if val and key == "staff_role" else None
            lines.append(f"**{key}:** {channel.mention if channel else role.mention if role else '❌ Não configurado'}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)


async def configure_detected_channels(guild: discord.Guild):
    found = []
    patterns = {
        "log_bot": ("log-bot", "logs-bot", "log do bot"),
        "log_pix": ("log-pix", "pix-log", "log chave pix"),
        "log_ticket": ("log-ticket", "ticket-log"),
        "log_fila": ("log-fila", "fila-log", "log mediador"),
    }
    text_channels = [c for c in guild.text_channels]
    for setting, needles in patterns.items():
        match = next((c for c in text_channels if any(n in c.name.lower() for n in needles)), None)
        if match:
            db.set_setting(guild.id, setting, str(match.id))
            found.append(f"**{setting}:** {match.mention}")
    staff_role = next((r for r in guild.roles if any(x in r.name.lower() for x in ("mediador", "staff", "admin", "aux"))), None)
    if staff_role:
        db.set_setting(guild.id, "staff_role", str(staff_role.id))
        found.append(f"**Cargo de equipe detectado:** {staff_role.mention}")
    queue_channel = next((c for c in text_channels if any(x in c.name.lower() for x in ("1x1-mobile", "fila", "1x1"))), None)
    if queue_channel:
        db.set_setting(guild.id, "queue_channel", str(queue_channel.id))
        found.append(f"**Canal de fila detectado:** {queue_channel.mention}")
    return found


class ChannelSetupView(discord.ui.View):
    def __init__(self, guild):
        super().__init__(timeout=180)
        self.add_item(ChannelSelect("log_bot", "Selecionar log do bot"))
        self.add_item(ChannelSelect("log_pix", "Selecionar log Pix"))
        self.add_item(ChannelSelect("log_ticket", "Selecionar log ticket"))
        self.add_item(ChannelSelect("log_fila", "Selecionar log fila"))
        self.guild = guild


class ChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, setting, placeholder):
        super().__init__(channel_types=[discord.ChannelType.text], placeholder=placeholder, min_values=1, max_values=1)
        self.setting = setting

    async def callback(self, interaction):
        if not is_owner(interaction):
            return await interaction.response.send_message("Apenas o dono pode configurar.", ephemeral=True)
        channel = self.values[0]
        db.set_setting(interaction.guild_id, self.setting, str(channel.id))
        await interaction.response.send_message(f"✅ {self.setting} configurado para {channel.mention}.", ephemeral=True)


class QueueChannelSelectView(discord.ui.View):
    def __init__(self, guild):
        super().__init__(timeout=120)
        self.add_item(QueueChannelSelect())


class QueueChannelSelect(discord.ui.ChannelSelect):
    def __init__(self):
        super().__init__(channel_types=[discord.ChannelType.text], placeholder="Canal onde ficará o painel de filas", min_values=1, max_values=1)

    async def callback(self, interaction):
        if not is_owner(interaction):
            return await interaction.response.send_message("Apenas o dono pode configurar.", ephemeral=True)
        ch = self.values[0]
        db.set_setting(interaction.guild_id, "queue_channel", str(ch.id))
        await ch.send(embed=make_embed("🎯 FILAS • FREE FIRE", "Escolha sua modalidade no menu abaixo."), view=QueueModeView())
        await interaction.response.send_message(f"✅ Painel publicado em {ch.mention}.", ephemeral=True)


QUEUE_TYPES = [
    ("1v1 Mobile", "mobile", "1x1"), ("2v2 Mobile", "mobile", "2x2"),
    ("3v3 Mobile", "mobile", "3x3"), ("4v4 Mobile", "mobile", "4x4"),
    ("1v1 Emulador", "emu", "1x1"), ("2v2 Emulador", "emu", "2x2"),
    ("3v3 Emulador", "emu", "3x3"), ("4v4 Emulador", "emu", "4x4"),
    ("2v2 Misto", "misto", "2x2"), ("3v3 Misto", "misto", "3x3"),
    ("4v4 Misto", "misto", "4x4"), ("1v1 1 de vida", "1vida", "1x1"),
    ("2v2 1 de vida", "1vida", "2x2"), ("3v3 1 de vida", "1vida", "3x3"),
    ("4v4 1 de vida", "1vida", "4x4"),
]


class QueueModeSelect(discord.ui.Select):
    def __init__(self):
        options = [discord.SelectOption(label=x[0], value="|".join(x), emoji="👽") for x in QUEUE_TYPES]
        super().__init__(placeholder="Selecione a fila", min_values=1, max_values=1, options=options, custom_id="org_lunar:queue_mode")

    async def callback(self, interaction):
        _, mode, size = self.values[0].split("|")
        await interaction.response.send_message(
            embed=make_embed(f"🎮 FILA {size.upper()} • {mode.upper()}",
                             "Selecione o valor e o estilo da partida. Sua foto e nome do Discord aparecerão no painel."),
            view=QueueEntryView(mode, size), ephemeral=True
        )


class QueueModeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(QueueModeSelect())


class QueueEntryView(discord.ui.View):
    def __init__(self, mode, size):
        super().__init__(timeout=180)
        self.mode, self.size = mode, size
        self.add_item(QueuePriceSelect(mode, size))


class QueuePriceSelect(discord.ui.Select):
    def __init__(self, mode, size):
        self.mode, self.size = mode, size
        options = [
            discord.SelectOption(label="R$ 2,00", value="2.00"),
            discord.SelectOption(label="R$ 1,00", value="1.00"),
            discord.SelectOption(label="R$ 0,75", value="0.75"),
            discord.SelectOption(label="R$ 0,50", value="0.50"),
        ]
        super().__init__(placeholder="Escolha o valor da fila", options=options, min_values=1, max_values=1)

    async def callback(self, interaction):
        await interaction.response.send_message(
            "Escolha o estilo da partida:", view=QueueStyleView(self.mode, self.size, float(self.values[0])),
            ephemeral=True
        )


class QueueStyleView(discord.ui.View):
    def __init__(self, mode, size, price):
        super().__init__(timeout=120)
        self.mode, self.size, self.price = mode, size, price

    @discord.ui.button(label="Normal", style=discord.ButtonStyle.success, emoji="✅")
    async def normal(self, interaction, button):
        await join_queue(interaction, self.mode, self.size, self.price, "Normal")

    @discord.ui.button(label="Gelo normal", style=discord.ButtonStyle.primary, emoji="🧊")
    async def gelo(self, interaction, button):
        await join_queue(interaction, self.mode, self.size, self.price, "Gelo normal")

    @discord.ui.button(label="Infinito", style=discord.ButtonStyle.primary, emoji="♾️")
    async def infinito(self, interaction, button):
        await join_queue(interaction, self.mode, self.size, self.price, "Infinito")

    @discord.ui.button(label="Sair", style=discord.ButtonStyle.danger, emoji="✖️")
    async def sair(self, interaction, button):
        await interaction.response.edit_message(content="Você saiu da seleção de fila.", embed=None, view=None)


async def join_queue(interaction, mode, size, price, style):
    guild = interaction.guild
    user = interaction.user
    key = f"{guild.id}:{mode}:{size}:{price:.2f}:{style}"
    waiting = db.queue_get(key)
    if any(int(row["user_id"]) == user.id for row in waiting):
        return await interaction.response.send_message("Você já está aguardando nessa fila.", ephemeral=True)
    team_size = int(size[0])
    if team_size != 1:
        team_size *= 2
    db.queue_add(key, user.id, user.display_name, str(user.display_avatar.url), price, style, mode, size)
    waiting = db.queue_get(key)
    await send_log(guild, "fila", f"{user.mention} entrou na fila **{size} {mode} • {style} • {money(price)}**.")
    if len(waiting) >= team_size:
        players = waiting[:team_size]
        for p in players:
            db.queue_remove(key, int(p["user_id"]))
        thread = await create_match_thread(interaction.channel, players, mode, size, price, style)
        await interaction.response.send_message(f"✅ Partida formada! Tópico privado: {thread.mention}", ephemeral=True)
    else:
        e = make_embed("⏳ VOCÊ ESTÁ NA FILA", f"**Modo:** {mode} • **Formato:** {size}\n**Estilo:** {style}\n**Valor:** {money(price)}\n**Jogadores aguardando:** {len(waiting)}/{team_size}")
        e.set_thumbnail(url=user.display_avatar.url)
        await interaction.response.send_message(embed=e, ephemeral=True)


async def create_match_thread(channel, players, mode, size, price, style):
    starter = await channel.send(embed=make_embed("⚔️ PARTIDA FORMADA", "Criando sala privada…"))
    thread = await channel.create_thread(
        name=f"partida-{size}-{mode}-{starter.id % 10000}",
        type=discord.ChannelType.private_thread,
        invitable=False,
        auto_archive_duration=1440
    )
    mentions = []
    for p in players:
        member = channel.guild.get_member(int(p["user_id"]))
        if member:
            try:
                await thread.add_user(member)
                mentions.append(member.mention)
            except discord.HTTPException:
                pass
    e = make_embed(
        "🔥 FILA ENCONTRADA • FREE FIRE",
        f"**Modo:** {mode.upper()}  •  **Formato:** {size.upper()}\n"
        f"**Estilo:** {style}\n**Valor por jogador:** {money(price)}\n\n"
        f"**Jogadores:** {' '.join(mentions)}\n\n"
        "Combinem a partida aqui. Um participante pode encerrar o tópico pelo botão abaixo."
    )
    for p in players[:4]:
        e.add_field(name=p["display_name"], value=f"[Avatar]({p['avatar_url']})", inline=True)
    await thread.send(embed=e, view=MatchThreadView())
    await send_log(channel.guild, "fila", f"Partida criada: {thread.mention} • {size} • {mode} • {style}.")
    return thread


class MatchThreadView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Sair / encerrar partida", style=discord.ButtonStyle.danger, emoji="🚪", custom_id="org_lunar:match_close")
    async def leave(self, interaction, button):
        if not isinstance(interaction.channel, discord.Thread):
            return await interaction.response.send_message("Este botão só funciona no tópico da partida.", ephemeral=True)
        await interaction.response.send_message("🚪 Partida encerrada. O tópico será removido.", ephemeral=True)
        await send_log(interaction.guild, "fila", f"{interaction.user.mention} encerrou {interaction.channel.name}.")
        await interaction.channel.delete(reason=f"Partida encerrada por {interaction.user.id}")


class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Abrir ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="org_lunar:ticket_open")
    async def open_ticket(self, interaction, button):
        guild = interaction.guild
        category = discord.utils.find(lambda c: "ATENDIMENTO" in c.name.upper(), guild.categories)
        existing = next((c for c in guild.text_channels if c.topic == f"ticket:{interaction.user.id}"), None)
        if existing:
            return await interaction.response.send_message(f"Você já tem um ticket aberto: {existing.mention}", ephemeral=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        staff_id = db.get_setting(guild.id, "staff_role")
        staff_role = guild.get_role(int(staff_id)) if staff_id else None
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        channel = await guild.create_text_channel(
            f"ticket-{interaction.user.name}".lower()[:90], category=category,
            overwrites=overwrites, topic=f"ticket:{interaction.user.id}"
        )
        await channel.send(
            f"{interaction.user.mention} seu atendimento foi aberto.",
            embed=make_embed("🎫 TICKET ABERTO", "Explique seu problema. A equipe responderá aqui."),
            view=CloseTicketView()
        )
        await interaction.response.send_message(f"✅ Ticket criado: {channel.mention}", ephemeral=True)
        await send_log(guild, "ticket", f"Ticket aberto por {interaction.user.mention}: {channel.mention}")


class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Fechar ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="org_lunar:ticket_close")
    async def close(self, interaction, button):
        if not interaction.user.guild_permissions.manage_channels and not is_owner(interaction):
            topic = interaction.channel.topic or ""
            if not topic.endswith(str(interaction.user.id)):
                return await interaction.response.send_message("Somente o autor do ticket ou a equipe pode fechar.", ephemeral=True)
        await interaction.response.send_message("Ticket será fechado em 3 segundos.", ephemeral=True)
        await send_log(interaction.guild, "ticket", f"Ticket {interaction.channel.name} fechado por {interaction.user.mention}.")
        await discord.utils.sleep_until(datetime.now(timezone.utc) + timedelta(seconds=3))
        await interaction.channel.delete(reason=f"Ticket fechado por {interaction.user.id}")


class AuxView(discord.ui.View):
    def __init__(self, guild):
        super().__init__(timeout=120)
        self.add_item(AuxWinnerSelect(guild))


class AuxWinnerSelect(discord.ui.UserSelect):
    def __init__(self, guild):
        super().__init__(placeholder="Selecione quem recebeu a vitória", min_values=1, max_values=1)
        self.guild = guild

    async def callback(self, interaction):
        if not is_owner(interaction) and not interaction.user.guild_permissions.manage_messages:
            return await interaction.response.send_message("Apenas equipe autorizada.", ephemeral=True)
        winner = self.values[0]
        db.add_win(self.guild.id, winner.id)
        await interaction.response.send_message(f"🏆 Vitória registrada para {winner.mention}.", ephemeral=True)
        await send_log(self.guild, "fila", f"Vitória registrada para {winner.mention} por {interaction.user.mention}.")


_persistent_views_registered = False
_commands_synced = False


@bot.event
async def on_ready():
    global _persistent_views_registered, _commands_synced

    # Registra as views persistentes apenas uma vez por processo.
    if not _persistent_views_registered:
        bot.add_view(QueueModeView())
        bot.add_view(TicketView())
        bot.add_view(CloseTicketView())
        bot.add_view(MatchThreadView())
        _persistent_views_registered = True

    # Sincroniza os slash commands uma vez; evita sincronização repetida
    # em reconexões do Gateway.
    if not _commands_synced:
        try:
            synced = await bot.tree.sync()
            _commands_synced = True
            log.info("Logado como %s | %s comandos sincronizados globalmente", bot.user, len(synced))
        except Exception:
            log.exception("Falha ao sincronizar comandos")

    log.info("Bot pronto.")


@bot.tree.command(name="config", description="Abre o painel privado de configuração do bot.")
async def config(interaction: discord.Interaction):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono pode abrir este painel.", ephemeral=True)
    await interaction.response.send_message(embed=make_embed(
        "🌙 CENTRAL DE CONFIGURAÇÃO",
        "Painel exclusivo do dono.\n\n"
        "🧱 **Auto Servidor:** recria categorias e canais (com confirmação).\n"
        "⚙️ **Auto Fila + Logs:** detecta canais existentes e configura os logs.\n"
        "🎯 **Escolher filas:** publica o painel de filas."
    ), view=ConfigView(interaction.guild), ephemeral=True)


@bot.tree.command(name="dono", description="Gera uma key de acesso temporária.")
@app_commands.describe(duracao="Ex.: 1m, 2h, 30m ou 30d", usos="Quantidade de ativações permitidas")
async def dono(interaction: discord.Interaction, duracao: str, usos: app_commands.Range[int, 1, 100] = 1):
    if not is_owner(interaction):
        return await interaction.response.send_message("Comando exclusivo do dono configurado no .env.", ephemeral=True)
    try:
        seconds = duration_to_seconds(duracao)
    except ValueError as e:
        return await interaction.response.send_message(str(e), ephemeral=True)
    key = "LUNAR-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(18))
    expires = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    db.create_key(key, interaction.guild_id, expires.isoformat(), usos)
    await interaction.response.send_message(
        embed=make_embed("🔑 KEY GERADA", f"```{key}```\n**Expira em:** <t:{int(expires.timestamp())}:F>\n**Usos:** {usos}\nGuarde esta chave; ela não será exibida novamente."),
        ephemeral=True
    )
    await send_log(interaction.guild, "bot", f"Key criada por {interaction.user.mention}; validade {duracao}; usos {usos}.")


@bot.tree.command(name="ativarkey", description="Ativa uma key de acesso.")
@app_commands.describe(chave="Cole sua key")
async def ativarkey(interaction: discord.Interaction, chave: str):
    status = db.activate_key(chave.strip().upper(), interaction.guild_id, interaction.user.id)
    messages = {
        "ok": "✅ Key ativada com sucesso.",
        "missing": "❌ Essa key não existe.",
        "expired": "⌛ Essa key expirou.",
        "used": "❌ Essa key já atingiu o limite de ativações.",
        "revoked": "❌ Essa key foi revogada."
    }
    await interaction.response.send_message(messages[status], ephemeral=True)
    if status == "ok":
        await send_log(interaction.guild, "bot", f"{interaction.user.mention} ativou uma key.")


@bot.tree.command(name="revogarkey", description="Revoga uma key.")
async def revogarkey(interaction: discord.Interaction, chave: str):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    db.revoke_key(chave.strip().upper())
    await interaction.response.send_message("✅ Se a key existia, foi revogada.", ephemeral=True)


@bot.tree.command(name="filas", description="Publica o painel interativo de filas.")
async def filas(interaction: discord.Interaction, canal: discord.TextChannel):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    await canal.send(embed=make_embed("🎯 FILAS • FREE FIRE", "Selecione a modalidade para entrar na fila."), view=QueueModeView())
    db.set_setting(interaction.guild_id, "queue_channel", str(canal.id))
    await interaction.response.send_message(f"Painel publicado em {canal.mention}.", ephemeral=True)


@bot.tree.command(name="ticketpainel", description="Publica o painel de abertura de tickets.")
async def ticketpainel(interaction: discord.Interaction, canal: discord.TextChannel):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    await canal.send(embed=make_embed("🎫 CENTRAL DE ATENDIMENTO", "Precisa de ajuda? Clique no botão abaixo para abrir um atendimento privado."), view=TicketView())
    await interaction.response.send_message(f"Painel publicado em {canal.mention}.", ephemeral=True)


@bot.tree.command(name="aux", description="Abre painel para registrar uma vitória.")
async def aux(interaction: discord.Interaction):
    if not is_owner(interaction) and not interaction.user.guild_permissions.manage_messages:
        return await interaction.response.send_message("Apenas equipe autorizada.", ephemeral=True)
    await interaction.response.send_message(embed=make_embed("🏆 REGISTRAR VITÓRIA", "Escolha o jogador que recebeu a vitória."), view=AuxView(interaction.guild), ephemeral=True)


@bot.tree.command(name="ranking", description="Mostra o ranking de vitórias.")
async def ranking(interaction: discord.Interaction):
    rows = db.top_wins(interaction.guild_id, 10)
    if not rows:
        return await interaction.response.send_message("Ainda não há vitórias registradas.", ephemeral=True)
    lines = []
    for i, row in enumerate(rows, 1):
        member = interaction.guild.get_member(int(row["user_id"]))
        mention = member.mention if member else "<@" + str(row["user_id"]) + ">"
        lines.append(f"**{i}.** {mention} — **{row['wins']}** vitórias")
    await interaction.response.send_message(embed=make_embed("🏆 RANKING DE FILAS", "\n".join(lines)))


@bot.tree.command(name="rankingmediador", description="Mostra o ranking de filas atendidas por mediadores.")
async def rankingmediador(interaction: discord.Interaction):
    rows = db.top_mediators(interaction.guild_id, 10)
    if not rows:
        return await interaction.response.send_message("Ainda não há atendimentos registrados.", ephemeral=True)
    lines = [f"**{i}.** <@{r['user_id']}> — **{r['count']}** filas" for i, r in enumerate(rows, 1)]
    await interaction.response.send_message(embed=make_embed("🛡️ RANKING DE MEDIADORES", "\n".join(lines)))


@bot.tree.command(name="mediador", description="Registra uma fila atendida pelo mediador.")
async def mediador(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 100] = 1):
    role_id = db.get_setting(interaction.guild_id, "staff_role")
    role = interaction.guild.get_role(int(role_id)) if role_id else None
    if not is_owner(interaction) and (not role or role not in interaction.user.roles):
        return await interaction.response.send_message("Apenas mediadores/equipe.", ephemeral=True)
    db.add_mediator(interaction.guild_id, interaction.user.id, quantidade)
    await interaction.response.send_message(f"✅ {quantidade} fila(s) registrada(s) para você.", ephemeral=True)
    await send_log(interaction.guild, "fila", f"{interaction.user.mention} registrou {quantidade} fila(s) mediada(s).")


@bot.tree.command(name="setpix", description="Configura a chave Pix exibida no painel.")
async def setpix(interaction: discord.Interaction, chave: str, titular: str):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    db.set_setting(interaction.guild_id, "pix_key", chave[:180])
    db.set_setting(interaction.guild_id, "pix_holder", titular[:100])
    await interaction.response.send_message("✅ Chave Pix configurada.", ephemeral=True)
    await send_log(interaction.guild, "pix", f"Chave Pix atualizada por {interaction.user.mention}. Titular: {titular}.")


@bot.tree.command(name="pix", description="Exibe os dados Pix configurados.")
async def pix(interaction: discord.Interaction):
    key = db.get_setting(interaction.guild_id, "pix_key")
    holder = db.get_setting(interaction.guild_id, "pix_holder")
    if not key:
        return await interaction.response.send_message("Chave Pix ainda não configurada.", ephemeral=True)
    await interaction.response.send_message(embed=make_embed("💳 PAGAMENTO PIX", f"**Titular:** {holder or 'Não informado'}\n**Chave:** `{key}`"), ephemeral=True)


@bot.tree.command(name="setlog", description="Vincula um canal a um tipo de log.")
@app_commands.choices(tipo=[
    app_commands.Choice(name="Bot", value="bot"), app_commands.Choice(name="Pix", value="pix"),
    app_commands.Choice(name="Ticket", value="ticket"), app_commands.Choice(name="Fila", value="fila")
])
async def setlog(interaction: discord.Interaction, tipo: app_commands.Choice[str], canal: discord.TextChannel):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    db.set_setting(interaction.guild_id, f"log_{tipo.value}", str(canal.id))
    await interaction.response.send_message(f"✅ Log **{tipo.name}** configurado em {canal.mention}.", ephemeral=True)


@bot.tree.command(name="setstaff", description="Define o cargo existente que terá acesso aos canais de equipe.")
async def setstaff(interaction: discord.Interaction, cargo: discord.Role):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    db.set_setting(interaction.guild_id, "staff_role", str(cargo.id))
    await interaction.response.send_message(f"✅ Cargo de equipe configurado: {cargo.mention}.", ephemeral=True)


@bot.tree.command(name="perfil", description="Mostra o perfil e as vitórias de um jogador.")
async def perfil(interaction: discord.Interaction, jogador: discord.Member = None):
    jogador = jogador or interaction.user
    wins = db.get_wins(interaction.guild_id, jogador.id)
    e = make_embed(f"👤 PERFIL • {jogador.display_name}", f"**Vitórias:** {wins}\n**ID:** `{jogador.id}`")
    e.set_thumbnail(url=jogador.display_avatar.url)
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="fila", description="Mostra a quantidade de jogadores aguardando em uma fila.")
@app_commands.describe(modo="mobile, emu, misto ou 1vida", formato="1x1, 2x2, 3x3 ou 4x4")
async def fila(interaction: discord.Interaction, modo: str, formato: str):
    if modo not in ("mobile", "emu", "misto", "1vida") or formato not in ("1x1", "2x2", "3x3", "4x4"):
        return await interaction.response.send_message("Modo/formato inválido.", ephemeral=True)
    total = db.queue_count_prefix(f"{interaction.guild_id}:{modo}:{formato}:")
    await interaction.response.send_message(f"⏳ **{formato} {modo}:** {total} jogador(es) aguardando.")


@bot.tree.command(name="limparfila", description="Limpa uma fila específica.")
async def limparfila(interaction: discord.Interaction, modo: str, formato: str):
    if not is_owner(interaction):
        return await interaction.response.send_message("Somente o dono.", ephemeral=True)
    db.queue_clear_prefix(f"{interaction.guild_id}:{modo}:{formato}:")
    await interaction.response.send_message("✅ Fila limpa.", ephemeral=True)
    await send_log(interaction.guild, "fila", f"Fila {formato} {modo} limpa por {interaction.user.mention}.")


@bot.tree.command(name="ajuda", description="Lista os comandos do bot.")
async def ajuda(interaction: discord.Interaction):
    cmds = [
        "/config — painel privado", "/dono — gerar key", "/ativarkey — ativar key",
        "/revogarkey — revogar key", "/filas — publicar painel", "/ticketpainel — painel de tickets",
        "/aux — registrar vitória", "/ranking — ranking de jogadores",
        "/rankingmediador — ranking de mediadores", "/mediador — registrar fila mediada",
        "/setpix e /pix — chave Pix", "/setlog — configurar logs", "/setstaff — cargo de equipe",
        "/perfil — perfil", "/fila — status da fila", "/limparfila — limpar fila", "/ajuda — ajuda"
    ]
    await interaction.response.send_message(embed=make_embed("📚 COMANDOS ORG LUNAR", "\n".join(f"• {c}" for c in cmds)), ephemeral=True)


bot.run(TOKEN)
