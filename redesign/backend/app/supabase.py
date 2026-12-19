"""Supabase clients.

admin_client(): service-role key, bypasses Row Level Security. Only for work no
    single user may do: creating accounts, approving workers, routing a case.
user_client(token): publishable key plus the caller's access token, so every
    query runs as that user and Row Level Security applies. One per request.
"""

from functools import lru_cache

from supabase import Client, ClientOptions, create_client

from app.config import settings


@lru_cache(maxsize=1)
def admin_client() -> Client:
    return create_client(
        settings.supabase_url(),
        settings.supabase_service_role_key(),
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )


def user_client(access_token: str) -> Client:
    client = create_client(
        settings.supabase_url(),
        settings.supabase_anon_key(),
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )
    client.postgrest.auth(access_token)
    return client
