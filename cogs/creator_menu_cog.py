import discord
from discord.ext import commands
from cogs.creator_menu.setup import WelcomeView, open_setup_menu
from config.i18n import command_kwargs


class CreatorMenuCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        self.bot.add_view(WelcomeView())

    @discord.slash_command(**command_kwargs("commands.setup"))
    @discord.default_permissions(manage_channels=True)
    async def setup(self, ctx):
        await open_setup_menu(self.bot, ctx.interaction)


def setup(bot):
    bot.add_cog(CreatorMenuCog(bot))
