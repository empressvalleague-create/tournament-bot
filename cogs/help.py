# -*- coding: utf-8 -*-
import discord
from discord.ext import commands
from discord import app_commands

PURPLE = 0x9b59b6

COMMANDS = [
    ("📅 Scheduling", [
        ("/schedule", "Create a private scheduling channel between two teams"),
        ("/confirm", "Propose a match time — both teams must confirm to finalize"),
        ("/coinflip", "Start a coin flip to kick off the map ban process"),
    ]),
    ("🗺️ Map Bans", [
        ("/pool", "Set the 7-map pool used for map bans (mod/admin only)"),
        ("/viewpool", "Show the current map pool"),
        ("/resetflip", "Reset the coinflip count for this channel (mod only)"),
    ]),
    ("📋 Roster", [
        ("/rosterchange", "Request a roster add or drop for your team"),
        ("/subrequest", "Request a temporary sub for your team"),
        ("/namechange", "Request a name change for a player"),
    ]),
    ("💬 Other", [
        ("/suggest", "Submit an anonymous suggestion to the suggestion box"),
        ("/help", "Show this help message"),
    ]),
]


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="help", description="Show all available commands")
    async def help(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="EMPRESS Bot — Commands",
            color=PURPLE
        )
        for category, cmds in COMMANDS:
            value = "\n".join(f"`{name}` — {desc}" for name, desc in cmds)
            embed.add_field(name=category, value=value, inline=False)
        embed.set_footer(text="Use any command by typing / in the chat box.")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Help(bot))
