import asyncio

async def async_retry(func, retries=3, delay=2):
    for i in range(retries):
        try:
            return await func()
        except Exception as e:
            if i == retries - 1:
                raise
            await asyncio.sleep(delay)