import logging

from aiogram import Router
from aiogram.types import ErrorEvent

logger = logging.getLogger("neotower.errors")
router = Router()


@router.error()
async def error_handler(event: ErrorEvent):
    logger.error(
        "Unhandled Telegram update error",
        exc_info=(type(event.exception), event.exception, event.exception.__traceback__),
    )
    return True


def setup_error_handler(dp):
    dp.include_router(router)
