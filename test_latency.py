import asyncio
import time
import aiohttp
from src.plugins.providers.market.finviz_screener import FinvizScreener
from src.plugins.clients.futu_openapi_client import FutuOpenAPIClient

async def test_finviz():
    print("Testing Finviz...")
    try:
        screener = FinvizScreener()
        start = time.time()
        # Find a method to call on screener
        # This will fail if FinvizScreener doesn't have fetch_data, let's just do a basic GET to finviz if needed.
        # But we want to test the actual implementation.
    except Exception as e:
        print(e)

# Let's just grep the files to understand the API first.
