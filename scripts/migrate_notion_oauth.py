"""
Migration script to add Notion OAuth columns to app_users table.
Run this once to add the missing columns to the PostgreSQL database.
"""

import asyncio
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.db.models import get_engine
from sqlalchemy import text


async def migrate():
    """Add Notion OAuth columns if they don't exist."""
    engine = get_engine()
    
    async with engine.begin() as conn:
        # Check if columns exist
        result = await conn.execute(
            text("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name='app_users' 
                AND column_name IN ('notion_access_token', 'notion_workspace_id', 'notion_workspace_name', 'notion_token_updated_at')
            """)
        )
        existing_columns = {row[0] for row in await result.fetchall()}
        
        # Add missing columns
        if "notion_access_token" not in existing_columns:
            print("Adding notion_access_token column...")
            await conn.execute(text("""
                ALTER TABLE app_users ADD COLUMN notion_access_token VARCHAR(500)
            """))
        
        if "notion_workspace_id" not in existing_columns:
            print("Adding notion_workspace_id column...")
            await conn.execute(text("""
                ALTER TABLE app_users ADD COLUMN notion_workspace_id VARCHAR(100)
            """))
        
        if "notion_workspace_name" not in existing_columns:
            print("Adding notion_workspace_name column...")
            await conn.execute(text("""
                ALTER TABLE app_users ADD COLUMN notion_workspace_name VARCHAR(255)
            """))
        
        if "notion_token_updated_at" not in existing_columns:
            print("Adding notion_token_updated_at column...")
            await conn.execute(text("""
                ALTER TABLE app_users ADD COLUMN notion_token_updated_at TIMESTAMP
            """))
        
        print("Migration complete!")


if __name__ == "__main__":
    asyncio.run(migrate())
