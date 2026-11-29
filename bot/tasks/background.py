import csv
import logging
import random
import time
from datetime import datetime, timezone
import discord
import asyncio
from cogs.control_vc.member_actions.handler.mute_deafen import clear_orphaned_sanctions
from cogs.manage_vcs.owner_role import can_manage_owner_role, remove_owner_role
from cogs.manage_vcs.owner_prefix import remove_owner_prefix
from cogs.manage_vcs.update_name import update_channel_name_and_control_msg
from api.stats import stats
from config.paths import STATS_LOG_PATH

logger = logging.getLogger(__name__)

STATS_INTERVAL = 300  # 5 minutes
TOPGG_INTERVAL = 3600  # posted hourly
STATS_LOG_HEADER = ["timestamp", "guilds", "users", "creators", "channels", "connected_users"]


def append_stats_log(guilds, users, creators, channels, connected_users):
    """Append one row of current stats to the CSV history log (for charting change over time)."""
    try:
        STATS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        write_header = not STATS_LOG_PATH.exists() or STATS_LOG_PATH.stat().st_size == 0
        with STATS_LOG_PATH.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(STATS_LOG_HEADER)
            writer.writerow([
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                guilds, users, creators, channels, connected_users,
            ])
    except Exception as e:
        logger.error(f"Failed to write stats log: {e}")


async def create_tasks(bot):
    if bot._background_tasks_started:
        logger.debug("Background tasks already running, skipping duplicate startup")
        return []

    bot._background_tasks_started = True
    tasks = []

    # These are the functions in this file that will run periodically in bot.loop
    functions = [
        update_temp_channel_names,
        update_presence,
        clear_empty_temp_channels,
        clear_stale_owner_roles,
        clear_stale_owner_prefixes,
    ]
    for func in functions:
        tasks.append(bot.loop.create_task(func(bot)))

    logger.debug(f"Created {len(tasks)} coroutine tasks")
    return tasks


# Technically shouldn't be required as manage_vcs.update_name.update_channel_name_and_control_msg is run every time a user leaves a vc
# This is here in case of desync. Only runs every 5 minutes. Will be reduced as bot is tested better.
async def update_temp_channel_names(bot):
    await bot.wait_until_ready()  # Ensure the bot is fully connected
    while not bot.is_closed():  # Run on a schedule
        try:
            logger.debug(f"Updating all temp channel names on schedule")
            temp_channel_ids = bot.repos.temp_channels.get_ids()
            await update_channel_name_and_control_msg(bot, temp_channel_ids)
        except Exception as e:
            logger.error(f"Error in {__name__} task: {e}")
        await asyncio.sleep(300 + random.uniform(0, 30))


async def update_presence(bot):
    await bot.wait_until_ready()  # Ensure the bot is fully connected
    last_topgg_post = None
    while not bot.is_closed():  # Run on a schedule
        try:
            status_text = bot.settings["status"].get("text", "")

            # Create variables if needed
            server_count = len(bot.guilds)

            # Calculate user count, could need ratelimiting in future? idk
            member_count = 0
            for guild in bot.guilds:
                member_count += guild.member_count

            # Get count of creator channels
            creator_count = len(bot.repos.creator_channels.get_ids())

            # Get count of temp channels
            temp_channel_count = len(bot.repos.temp_channels.get_ids())

            # Count users currently connected to temp channels
            connected_users = 0
            for channel_id in bot.repos.temp_channels.get_ids():
                channel = bot.get_channel(channel_id)
                if channel is not None:
                    connected_users += len(channel.members)

            # Format from settings
            status = status_text.format(**locals())
            await bot.change_presence(activity=discord.Game(status))
            logger.debug(f"Updated presence to \'{status}\'")

            # Post guild count to TopGG
            if bot.topgg_client and (
                last_topgg_post is None or time.monotonic() - last_topgg_post >= TOPGG_INTERVAL
            ):
                await bot.topgg_client.post_guild_count()
                last_topgg_post = time.monotonic()
                logger.debug(f"Posted Guild Count to TOPGG; {server_count}")

            # Update Stats object for API
            with stats.lock:
                stats.guilds = server_count
                stats.users = member_count
                stats.creators = creator_count
                stats.channels = temp_channel_count
                stats.connected_users = connected_users

            append_stats_log(server_count, member_count, creator_count, temp_channel_count, connected_users)

        except Exception as e:
            logger.error(f"Error in {__name__} task: {e}")

        await asyncio.sleep(STATS_INTERVAL)  # 5 minutes


# Known bug that if this triggers while a user is creating a temp channel and is yet to be moved, this may delete the channel and cause an error
async def clear_empty_temp_channels(bot):
    await bot.wait_until_ready()  # Ensure the bot is fully connected
    while not bot.is_closed():  # Run on a schedule
        try:
            logger.debug("Clearing empty temp channels...")

            # Clean up empty temp channels
            temp_channel_ids = bot.repos.temp_channels.get_ids()
            for channel_id in temp_channel_ids:
                channel = bot.get_channel(channel_id)
                if channel is None:
                    logger.debug(f"Removing unfound/deleted temp channel {channel_id} from database")
                    bot.repos.temp_channels.remove(channel_id)
                    continue

                # Having member intent should mean this is not needed
                if not channel.guild.chunked:  # Only chunk if not already done
                    logger.debug(f"Fetching all members for guild {channel.guild.name} to populate cache")
                    await channel.guild.chunk()

                if len(channel.members) == 0:
                    logger.debug(f"Deleting empty temp channel '{channel.name}' in guild '{channel.guild.name}'")
                    try:
                        await channel.delete()
                        bot.repos.temp_channels.remove(channel.id)
                    except discord.NotFound:
                        bot.repos.temp_channels.remove(channel.id)
                        logger.debug(
                            f"Empty temp channel {channel.id} already deleted in guild '{channel.guild.name}', removed db entry"
                        )
                    except discord.Forbidden as e:
                        logger.warning(
                            f"Permission error deleting empty temp channel {channel.id} in guild '{channel.guild.name}': {e}"
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to delete empty temp channel {channel.id} in guild '{channel.guild.name}': {e}"
                        )

            # If someone mutes a user and that user never joins a vc. this clears their sanctions
            # Otherwise sanctions for past temp channels are only cleared upon the user joining any vc
            await clear_orphaned_sanctions(bot)

        except Exception as e:
            logger.error(f"Error in {__name__} task: {e}")

        await asyncio.sleep(300)  # 5 minutes (300 seconds)


async def clear_stale_owner_roles(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            logger.debug("Clearing stale owner roles...")

            for guild in bot.guilds:
                settings = bot.repos.guild_settings.get(guild.id)
                if settings is None:
                    continue

                owner_role_id = settings["owner_role_id"]
                if not owner_role_id:
                    continue

                owner_role = guild.get_role(owner_role_id)
                if owner_role is None:
                    continue

                if not can_manage_owner_role(guild, owner_role):
                    continue

                if not guild.chunked:
                    logger.debug(f"Fetching all members for guild {guild.name} to populate cache")
                    await guild.chunk()

                db_owners = set(bot.repos.temp_channels.get_owner_ids(guild.id))
                logger.debug(f"Removing owner role from non db owners in {guild.name}")
                for member in owner_role.members:
                    if member.id not in db_owners:
                        await remove_owner_role(bot, member)

        except Exception as e:
            logger.error(f"Error in {__name__} task: {e}")

        await asyncio.sleep(300)  # 5 minutes (300 seconds)


async def clear_stale_owner_prefixes(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            logger.debug("Clearing stale owner prefixes...")

            for guild in bot.guilds:
                settings = bot.repos.guild_settings.get(guild.id)
                if settings is None:
                    continue

                owner_prefix = settings["owner_prefix"]
                if not owner_prefix:
                    continue

                if not guild.chunked:
                    logger.debug(f"Fetching all members for guild {guild.name} to populate cache")
                    await guild.chunk()

                db_owners = set(bot.repos.temp_channels.get_owner_ids(guild.id))
                for member in guild.members:
                    if member.bot:
                        continue
                    if member.nick is None or not member.nick.startswith(owner_prefix):
                        continue
                    if member.id not in db_owners:
                        await remove_owner_prefix(bot, member)

        except Exception as e:
            logger.error(f"Error in {__name__} task: {e}")

        await asyncio.sleep(300)  # 5 minutes (300 seconds)
