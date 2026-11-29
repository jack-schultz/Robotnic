import logging
import discord
from config.i18n import t

logger = logging.getLogger(__name__)

# collates permission errors per guild
guild_id_index = 0
role_id_index = 1
problem_index = 2
# (guild_id, role_id, problem) as defined above
_reported_problems: set[tuple[int, int, str]] = set()


def _warn(guild, owner_role, problem):
    key = (guild.id, owner_role.id, problem)
    if key in _reported_problems:
        return
    _reported_problems.add(key)
    logger.warning(f"Cannot manage owner role `{owner_role.name}` in guild '{guild.name}': {problem}")


def _clear_warns(guild_id, owner_role_id):
    # Difference update removes the passed in values
    _reported_problems.difference_update(
        {
            # Selects all warnings that match both guild_id and role_id
            warning for warning in _reported_problems
            if (
                warning[guild_id_index] == guild_id.id
                and
                warning[role_id_index] == owner_role_id.id
            )
        }
    )


def can_manage_owner_role(guild, owner_role):
    """Return True if the bot is allowed to add/remove owner_role in guild."""
    me = guild.me
    if not me.guild_permissions.manage_roles:
        _warn(guild, owner_role, "missing `manage_roles` permission")
        return False

    # Bot cannot manage roles equal to or higher than its highest role
    if owner_role >= me.top_role:
        _warn(
            guild,
            owner_role,
            f"role is equal to or higher than the bot's top role `{me.top_role.name}`",
        )
        return False

    _clear_warns(guild, owner_role)
    return True


async def _remove_role(member, owner_role, lang):
    try:
        await member.remove_roles(owner_role, reason=t("owner.role_reason", lang))
        logger.debug(
            f"Removed owner role `{owner_role.name}` from {member} in guild '{member.guild.name}'"
        )
    except discord.Forbidden as e:
        logger.warning(
            f"Permission error removing owner role `{owner_role.name}` from {member} in guild '{member.guild.name}'. {e}"
        )
    except discord.HTTPException as e:
        logger.debug(
            f"Could not remove owner role `{owner_role.name}` from {member} in guild '{member.guild.name}'. {e}"
        )


async def _give_role(member, owner_role, lang):
    try:
        await member.add_roles(owner_role, reason=t("owner.role_reason", lang))
        logger.debug(
            f"Assigned owner role `{owner_role.name}` to {member} in guild '{member.guild.name}'"
        )
    except discord.Forbidden as e:
        logger.warning(
            f"Permission error assigning owner role `{owner_role.name}` to {member} in guild '{member.guild.name}'. {e}"
        )
    except discord.HTTPException as e:
        logger.debug(
            f"Could not assign owner role `{owner_role.name}` to {member} in guild '{member.guild.name}'. {e}"
        )


async def _get_owner_role(bot, member):
    settings = bot.repos.guild_settings.get(member.guild.id)
    if settings is None:
        logger.debug(
            f"Skipping owner role for {member} in guild '{member.guild.name}': no guild settings."
        )
        return

    owner_role_id = settings["owner_role_id"]
    if owner_role_id is None:
        logger.debug(
            f"Skipping owner role for {member} in guild '{member.guild.name}': owner role not configured."
        )
        return

    owner_role = member.guild.get_role(owner_role_id)
    if owner_role is None:
        logger.warning(
            f"Configured owner role {owner_role_id} not found for {member} in guild '{member.guild.name}'"
        )
        return

    return owner_role


async def give_owner_role(bot, member):
    owner_role = await _get_owner_role(bot, member)
    if not isinstance(owner_role, discord.Role):
        return

    if owner_role in member.roles:
        return

    if not can_manage_owner_role(member.guild, owner_role):
        return

    await _give_role(member, owner_role, bot.repos.guild_settings.get_language(member.guild.id))


async def remove_owner_role(bot, member):
    owner_role = await _get_owner_role(bot, member)
    if not isinstance(owner_role, discord.Role):
        return

    if owner_role not in member.roles:
        return

    if not can_manage_owner_role(member.guild, owner_role):
        return

    await _remove_role(member, owner_role, bot.repos.guild_settings.get_language(member.guild.id))
