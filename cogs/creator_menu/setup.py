import logging
import discord
from cogs.creator_menu.views import CreateView
from config.i18n import t

logger = logging.getLogger(__name__)
OPEN_SETUP_CUSTOM_ID = "open_setup_menu"


async def open_setup_menu(bot, interaction: discord.Interaction):
    """Responds to the interaction with the creator menu. Used by /setup and the welcome message's setup button."""
    guild = interaction.guild
    lang = bot.repos.guild_settings.get_language(guild.id)

    if not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message(
            t("setup.missing_permission", lang, mention=interaction.user.mention), ephemeral=True
        )
        return

    for channel_id in bot.repos.creator_channels.get_ids(guild.id):
        if bot.get_channel(channel_id) is None:
            logger.warning(f"Removing unfound/deleted creator channel {channel_id} from database in guild '{guild.name}'")
            bot.repos.creator_channels.remove(channel_id)

    view = CreateView(author=interaction.user, guild=guild, bot=bot)
    embeds = view.render()
    view.message = await interaction.response.send_message(interaction.user.mention, embeds=embeds, view=view)


class WelcomeView(discord.ui.View):
    def __init__(self, lang=None):
        super().__init__(timeout=None)

        setup_button = discord.ui.Button(
            label=t("guild_join.open_setup", lang),
            style=discord.ButtonStyle.success,
            custom_id=OPEN_SETUP_CUSTOM_ID
        )
        setup_button.callback = self.open_setup
        self.add_item(setup_button)

        self.add_item(discord.ui.Button(
            label=t("guild_join.contact_support", lang),
            style=discord.ButtonStyle.link,
            url="https://discord.gg/rcAREJyMV5"
        ))

    async def open_setup(self, interaction: discord.Interaction):
        await open_setup_menu(interaction.client, interaction)
