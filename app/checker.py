import asyncio
import time


async def check_tcp_latency(server: str, port: int, timeout: float = 5.0) -> tuple[bool, int | None]:
    started = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(server, port),
            timeout=timeout,
        )
        writer.close()
        await writer.wait_closed()
        latency = int((time.perf_counter() - started) * 1000)
        return True, latency
    except Exception:
        return False, None

