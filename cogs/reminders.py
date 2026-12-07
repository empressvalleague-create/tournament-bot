# -*- coding: utf-8 -*-
import discord
from discord.ext import commands
import json, os, asyncio
from datetime import datetime, timezone

REMINDER_FILE = "/opt/render/project/src/data/match_reminders.json"
PURPLE = 0x9b59b6


def load_json(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"load_json error ({path}): {e}")
        return {}


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"save_json error ({path}): {e}")


class Reminders(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._task = None

    async def cog_load(self):
        self._task = self.bot.loop.create_task(self._reminder_loop())

    async def cog_unload(self):
        if self._task:
            self._task.cancel()

    async def _reminder_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                now = int(datetime.now(timezone.utc).timestamp())
                reminders = load_json(REMINDER_FILE)
                changed = False
                for key, entry in list(reminders.items()):
                    if entry.get("sent"):
                        continue
                    if now < entry["remind_at"]:
                        continue
                    # Time to send
                    guild = self.bot.get_guild(entry["guild_id"])
                    if guild:
                        await self._send_reminders(guild, entry)
                    reminders[key]["sent"] = True
                    changed = True
                if changed:
                    save_json(REMINDER_FILE, reminders)
            except Exception as e:
                print(f"Reminder loop error: {e}")
            await asyncio.sleep(60)

    async def _send_reminders(self, guild: discord.Guild, entry: dict):
        t1_role = guild.get_role(entry["team1_role_id"])
        t2_role = guild.get_role(entry["team2_role_id"])
        unix = entry["match_unix"]
        embed = discord.Embed(
            title="⏰ Match Reminder — 1 Hour Away!",
            description=(
                f"**{entry['team1_name']}** vs **{entry['team2_name']}**\n"
                f"<t:{unix}:F> (<t:{unix}:R>)"
            ),
            color=PURPLE
        )
        members_to_dm = set()
        for role in [t1_role, t2_role]:
            if role:
                for member in role.members:
                    members_to_dm.add(member)
        for member in members_to_dm:
            try:
                await member.send(embed=embed)
            except discord.Forbidden:
                pass
            except Exception as e:
                print(f"Reminder DM error for {member}: {e}")


async def setup(bot: commands.Bot):
    await bot.add_cog(Reminders(bot))
