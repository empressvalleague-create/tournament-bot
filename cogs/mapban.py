# -*- coding: utf-8 -*-
import discord
from discord.ext import commands
from discord import app_commands
from discord.ui import View, Button
import json, os, random
from datetime import datetime

MAPBAN_FILE     = "/opt/render/project/src/data/mapban_sessions.json"
POOL_FILE       = "/opt/render/project/src/data/map_pool.json"
COINFLIP_FILE   = "/opt/render/project/src/data/coinflip_counts.json"
MAX_COINFLIPS   = 3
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

def is_schedule_channel(channel) -> bool:
    if not isinstance(channel, discord.TextChannel):
        return False
    if channel.category is None:
        return False
    cat = channel.category.name.lower()
    return "schedule" in cat or "scheduling" in cat or "devour" in cat or "dismiss" in cat

def get_session(channel_id: int):
    return load_json(MAPBAN_FILE).get(str(channel_id))

def save_session(channel_id: int, session: dict):
    sessions = load_json(MAPBAN_FILE)
    sessions[str(channel_id)] = session
    save_json(MAPBAN_FILE, sessions)

def delete_session(channel_id: int):
    sessions = load_json(MAPBAN_FILE)
    sessions.pop(str(channel_id), None)
    save_json(MAPBAN_FILE, sessions)

def load_pool(guild_id):
    return load_json(POOL_FILE).get(str(guild_id), [])

def save_pool(guild_id, maps):
    data = load_json(POOL_FILE)
    data[str(guild_id)] = maps
    save_json(POOL_FILE, data)

def get_coinflip_count(channel_id: int) -> int:
    return load_json(COINFLIP_FILE).get(str(channel_id), 0)

def get_team_roles_from_channel(channel: discord.TextChannel) -> list[discord.Role]:
    """Return the two team roles from a schedule channel's permission overwrites."""
    skip_keywords = {"moderator", "admin", "mod", "everyone", "bot", "staff"}
    roles = []
    for target, overwrite in channel.overwrites.items():
        if not isinstance(target, discord.Role):
            continue
        if target.is_default():
            continue
        name_lower = target.name.lower()
        if any(kw in name_lower for kw in skip_keywords):
            continue
        if overwrite.read_messages:
            roles.append(target)
    return roles[:2]

def increment_coinflip_count(channel_id: int) -> int:
    data = load_json(COINFLIP_FILE)
    data[str(channel_id)] = data.get(str(channel_id), 0) + 1
    save_json(COINFLIP_FILE, data)
    return data[str(channel_id)]

# Ban/pick/side sequence
STEPS = [
    ("team1", "ban"),
    ("team2", "ban"),
    ("team1", "pick"),
    ("team2", "side"),
    ("team2", "pick"),
    ("team1", "side"),
    ("team1", "ban"),
    ("team2", "pick"),
    ("team1", "side"),
]

def next_action_text(session: dict) -> str:
    step = session["step"]
    if step >= len(STEPS):
        return ""
    team_key, action = STEPS[step]
    role_id = session[team_key + "_role_id"]
    if action == "ban":
        return f"<@&{role_id}> — select a map to **BAN**."
    elif action == "pick":
        return f"<@&{role_id}> — select a map to **PICK**."
    elif action == "side":
        return f"<@&{role_id}> — select your **side**."
    return ""

def summary_embed(session: dict, done: bool = False) -> discord.Embed:
    embed = discord.Embed(
        title="Map Ban Complete!" if done else "Map Ban in Progress",
        color=PURPLE,
        timestamp=datetime.utcnow()
    )
    embed.add_field(
        name="Teams",
        value=f"Team 1: <@&{session['team1_role_id']}>\nTeam 2: <@&{session['team2_role_id']}>",
        inline=False
    )
    bans  = session.get("bans", [])
    picks = session.get("picks", [])
    sides = session.get("sides", [])  # each entry is the attacker's team name
    if bans:
        embed.add_field(name="Banned Maps", value="\n".join(f"- {b}" for b in bans), inline=True)
    if picks:
        lines = []
        for i, p in enumerate(picks):
            attacker = sides[i] if i < len(sides) else "TBD"
            lines.append(f"Map {i+1}: **{p}** — Attacker: {attacker}")
        embed.add_field(name="Picked Maps", value="\n".join(lines), inline=False)
    if not done:
        nxt = next_action_text(session)
        if nxt:
            embed.add_field(name="Next", value=nxt, inline=False)
    return embed


class MapButton(discord.ui.Button):
    def __init__(self, label, style, channel_id, role_id, action, team_key, value):
        super().__init__(label=label, style=style)
        self.channel_id = channel_id
        self.role_id    = role_id
        self.action     = action
        self.team_key   = team_key
        self.value      = value  # map name or "Attack"/"Defense"

    async def callback(self, interaction: discord.Interaction):
        try:
            if self.role_id not in [r.id for r in interaction.user.roles]:
                await interaction.response.send_message("It's not your turn.", ephemeral=True)
                return
            session = get_session(self.channel_id)
            if not session:
                await interaction.response.send_message("No active map ban session found.", ephemeral=True)
                return

            if self.action == "ban":
                session["bans"].append(self.value)
            elif self.action == "pick":
                session["picks"].append(self.value)
            elif self.action == "side":
                other_key = "team2" if self.team_key == "team1" else "team1"
                attacker = session[self.team_key + "_name"] if self.value == "Attack" else session[other_key + "_name"]
                session["sides"].append(attacker)

            session["step"] += 1
            save_session(self.channel_id, session)

            if session["step"] >= len(STEPS):
                await interaction.response.edit_message(embed=summary_embed(session, done=True), view=None)
                delete_session(self.channel_id)
            else:
                await interaction.response.edit_message(embed=summary_embed(session), view=MapBanView(session, self.channel_id))
        except Exception as e:
            print(f"MapButton error: {e}")
            try:
                await interaction.response.send_message("Something went wrong. Please try again.", ephemeral=True)
            except Exception:
                pass


class MapBanView(View):
    def __init__(self, session: dict, channel_id: int):
        super().__init__(timeout=None)
        self.channel_id = channel_id
        step = session["step"]
        team_key, action = STEPS[step]
        role_id = session[team_key + "_role_id"]

        if action in ("ban", "pick"):
            used = set(session.get("bans", [])) | set(session.get("picks", []))
            available = [m for m in session.get("pool", []) if m not in used]
            style = discord.ButtonStyle.red if action == "ban" else discord.ButtonStyle.green
            for map_name in available:
                self.add_item(MapButton(
                    label=map_name, style=style,
                    channel_id=channel_id, role_id=role_id,
                    action=action, team_key=team_key, value=map_name
                ))
        elif action == "side":
            self.add_item(MapButton(
                label="Attack", style=discord.ButtonStyle.blurple,
                channel_id=channel_id, role_id=role_id,
                action="side", team_key=team_key, value="Attack"
            ))
            self.add_item(MapButton(
                label="Defense", style=discord.ButtonStyle.grey,
                channel_id=channel_id, role_id=role_id,
                action="side", team_key=team_key, value="Defense"
            ))


class CoinFlipView(View):
    def __init__(self, caller_id, team1_role_id, team1_name, team2_role_id, team2_name):
        super().__init__(timeout=120)
        self.caller_id     = caller_id
        self.team1_role_id = team1_role_id
        self.team1_name    = team1_name
        self.team2_role_id = team2_role_id
        self.team2_name    = team2_name

    @discord.ui.button(label="Heads", style=discord.ButtonStyle.blurple)
    async def heads(self, interaction: discord.Interaction, button: Button):
        await self._flip(interaction, "Heads")

    @discord.ui.button(label="Tails", style=discord.ButtonStyle.grey)
    async def tails(self, interaction: discord.Interaction, button: Button):
        await self._flip(interaction, "Tails")

    async def _flip(self, interaction: discord.Interaction, choice: str):
        if interaction.user.id != self.caller_id:
            await interaction.response.send_message("Only the person who ran /coinflip can call it.", ephemeral=True)
            return
        result = random.choice(["Heads", "Tails"])
        won = (choice == result)
        member_role_ids = [r.id for r in interaction.user.roles]
        caller_is_team1 = self.team1_role_id in member_role_ids
        if caller_is_team1:
            winner_role_id = self.team1_role_id if won else self.team2_role_id
            winner_name    = self.team1_name    if won else self.team2_name
            loser_role_id  = self.team2_role_id if won else self.team1_role_id
            loser_name     = self.team2_name    if won else self.team1_name
        else:
            winner_role_id = self.team2_role_id if won else self.team1_role_id
            winner_name    = self.team2_name    if won else self.team1_name
            loser_role_id  = self.team1_role_id if won else self.team2_role_id
            loser_name     = self.team1_name    if won else self.team2_name
        embed = discord.Embed(
            title="Coin Flip Result!",
            description=(
                f"You called: **{choice}**\nResult: **{result}**\n\n"
                f"**{winner_name}** wins the flip!\n\n"
                f"<@&{winner_role_id}> — pick which team you want to be:"
            ),
            color=PURPLE
        )
        view = PickTeamView(
            winner_role_id=winner_role_id, winner_name=winner_name,
            loser_role_id=loser_role_id,   loser_name=loser_name,
            channel_id=interaction.channel.id,
            guild_id=interaction.guild.id
        )
        await interaction.response.edit_message(embed=embed, view=view)


class PickTeamView(View):
    def __init__(self, winner_role_id, winner_name, loser_role_id, loser_name, channel_id, guild_id):
        super().__init__(timeout=120)
        self.winner_role_id = winner_role_id
        self.winner_name    = winner_name
        self.loser_role_id  = loser_role_id
        self.loser_name     = loser_name
        self.channel_id     = channel_id
        self.guild_id       = guild_id

    def _is_winner(self, interaction):
        return self.winner_role_id in [r.id for r in interaction.user.roles]

    @discord.ui.button(label="We'll be Team 1 (bans first)", style=discord.ButtonStyle.green)
    async def be_team1(self, interaction: discord.Interaction, button: Button):
        if not self._is_winner(interaction):
            await interaction.response.send_message("Only the flip winner can choose.", ephemeral=True)
            return
        await self._start(interaction, team1_id=self.winner_role_id, team1_name=self.winner_name, team2_id=self.loser_role_id, team2_name=self.loser_name)

    @discord.ui.button(label="We'll be Team 2", style=discord.ButtonStyle.blurple)
    async def be_team2(self, interaction: discord.Interaction, button: Button):
        if not self._is_winner(interaction):
            await interaction.response.send_message("Only the flip winner can choose.", ephemeral=True)
            return
        await self._start(interaction, team1_id=self.loser_role_id, team1_name=self.loser_name, team2_id=self.winner_role_id, team2_name=self.winner_name)

    async def _start(self, interaction, team1_id, team1_name, team2_id, team2_name):
        pool = load_pool(self.guild_id)
        if not pool:
            await interaction.response.send_message("No map pool set. An admin must run /pool first.", ephemeral=True)
            return
        session = {
            "channel_id": self.channel_id,
            "team1_role_id": team1_id,
            "team1_name": team1_name,
            "team2_role_id": team2_id,
            "team2_name": team2_name,
            "pool": pool,
            "step": 0,
            "bans": [],
            "picks": [],
            "sides": [],
            "started_at": datetime.utcnow().isoformat()
        }
        save_session(self.channel_id, session)
        increment_coinflip_count(self.channel_id)
        await interaction.response.edit_message(embed=summary_embed(session), view=MapBanView(session, self.channel_id))
        try:
            msg = await interaction.original_response()
            await msg.pin()
        except Exception:
            pass


class MapBan(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="pool", description="Set the 7-map pool used for map bans (admin/mod only)")
    @app_commands.describe(maps="Comma-separated list of exactly 7 maps")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def pool(self, interaction: discord.Interaction, maps: str):
        map_list = [m.strip() for m in maps.split(",") if m.strip()]
        if len(map_list) != 7:
            await interaction.response.send_message(
                f"Please provide exactly 7 maps separated by commas (got {len(map_list)}).", ephemeral=True
            )
            return
        save_pool(interaction.guild.id, map_list)
        embed = discord.Embed(title="Map Pool Set", color=PURPLE,
                              description="\n".join(f"{i+1}. {m}" for i, m in enumerate(map_list)))
        await interaction.response.send_message(embed=embed)

    @pool.error
    async def pool_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message("You need the Manage Server permission to set the map pool.", ephemeral=True)

    @app_commands.command(name="coinflip", description="Start a coin flip to begin the map ban process")
    async def coinflip(self, interaction: discord.Interaction):
        if not is_schedule_channel(interaction.channel):
            await interaction.response.send_message("This command can only be used inside a scheduling channel.", ephemeral=True)
            return
        if get_session(interaction.channel.id):
            await interaction.response.send_message("A map ban is already in progress in this channel.", ephemeral=True)
            return
        count = get_coinflip_count(interaction.channel.id)
        if count >= MAX_COINFLIPS:
            await interaction.response.send_message(
                f"This channel has already used `/coinflip` {MAX_COINFLIPS} times. No more map bans allowed here.",
                ephemeral=True
            )
            return
        if not load_pool(interaction.guild.id):
            await interaction.response.send_message("No map pool set. An admin must run `/pool` first.", ephemeral=True)
            return

        team_roles = get_team_roles_from_channel(interaction.channel)
        if len(team_roles) < 2:
            await interaction.response.send_message(
                "Couldn't detect both team roles from this channel. Make sure the two team roles have access here.",
                ephemeral=True
            )
            return
        team1, team2 = team_roles[0], team_roles[1]

        member_roles = [r.id for r in interaction.user.roles]
        if team1.id not in member_roles and team2.id not in member_roles:
            await interaction.response.send_message("You must be on one of the two teams to start the flip.", ephemeral=True)
            return
        embed = discord.Embed(
            title="Coin Flip!",
            description=f"**{team1.name}** vs **{team2.name}**\n\n<@{interaction.user.id}> is calling — Heads or Tails?",
            color=PURPLE
        )
        await interaction.response.send_message(
            embed=embed,
            view=CoinFlipView(
                caller_id=interaction.user.id,
                team1_role_id=team1.id, team1_name=team1.name,
                team2_role_id=team2.id, team2_name=team2.name
            )
        )

    @app_commands.command(name="resetflip", description="Restart map bans with the same flip result (mod only)")
    async def resetflip(self, interaction: discord.Interaction):
        is_mod = interaction.user.guild_permissions.manage_channels or \
                 any("moderator" in r.name.lower() for r in interaction.user.roles)
        if not is_mod:
            await interaction.response.send_message("You need the Moderator role or Manage Channels permission.", ephemeral=True)
            return

        session = get_session(interaction.channel.id)
        if session:
            # Reset bans/picks/sides but keep the flip outcome (team1/team2 assignment)
            session["step"] = 0
            session["bans"] = []
            session["picks"] = []
            session["sides"] = []
            session["started_at"] = datetime.utcnow().isoformat()
            save_session(interaction.channel.id, session)
            await interaction.response.send_message("✅ Map bans reset — same flip outcome, starting over.", ephemeral=True)
            msg = await interaction.channel.send(embed=summary_embed(session), view=MapBanView(session, interaction.channel.id))
            try:
                await msg.pin()
            except Exception:
                pass
        else:
            # No active session — just clear the count so /coinflip can be used again
            data = load_json(COINFLIP_FILE)
            data.pop(str(interaction.channel.id), None)
            save_json(COINFLIP_FILE, data)
            await interaction.response.send_message("✅ No active session found — coinflip count cleared so you can start fresh.", ephemeral=True)

    @app_commands.command(name="viewpool", description="Show the current map pool")
    async def viewpool(self, interaction: discord.Interaction):
        pool = load_pool(interaction.guild.id)
        if not pool:
            await interaction.response.send_message("No map pool has been set yet. An admin can set one with `/pool`.", ephemeral=True)
            return
        embed = discord.Embed(
            title="Current Map Pool",
            description="\n".join(f"{i+1}. {m}" for i, m in enumerate(pool)),
            color=PURPLE
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(MapBan(bot))
