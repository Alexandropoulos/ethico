import os

from dotenv import load_dotenv
from supabase import AsyncClient, acreate_client
from supabase.client import AsyncClientOptions

load_dotenv()


async def create_supabase_client() -> AsyncClient:
    return await acreate_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_PUBLISHABLE_KEY"],
        options=AsyncClientOptions(
            persist_session=False,
            auto_refresh_token=False,
        ),
    )
