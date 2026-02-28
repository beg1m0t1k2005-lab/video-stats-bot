import asyncio
import json
import os
import datetime
import openai
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from dotenv import load_dotenv
from database import init_db, async_session
from models import User, Video, VideoSnapshot

load_dotenv()

bot = Bot(token="8643258453:AAFy_Oa4J4-pAnuJW6BP5gOIh8MTsODLQ-o")
dp = Dispatcher()

openai.api_key = "sk-a9cc648f79f84d489a500ccdb1f0fe98"
openai.api_base = "https://api.deepseek.com"

PROMPT_SCHEMA = """
You are a PostgreSQL expert. Write ONLY raw SQL, no markdown, no explanation.
The database has two tables:
1. 'videos' (id, creator_id, video_created_at, views_count, likes_count, comments_count, reports_count).
2. 'video_snapshots' (id, video_id, views_count, likes_count, comments_count, reports_count, delta_views_count, delta_likes_count, delta_comments_count, delta_reports_count, created_at).
Your SQL MUST return ONLY ONE row and ONE column containing a numeric result. Use COALESCE(..., 0) for SUMs.
For questions about specific dates, use created_at::date or video_created_at::date.
"""

def parse_date(date_str):
    try:
        return datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except:
        return datetime.datetime.now(datetime.timezone.utc)

async def import_data():
    if not os.path.exists('videos.json'):
        print("ОШИБКА: файл videos.json не найден")
        return
    
    try:
        async with async_session() as session:
            with open('videos.json', 'r', encoding='utf-8') as f:
                content = json.load(f)
            
            data = []
            if isinstance(content, dict):
                for val in content.values():
                    if isinstance(val, list):
                        data = val
                        break
            else:
                data = content

            for item in data:
                v_stmt = insert(Video).values(
                    id=str(item.get('id')),
                    creator_id=str(item.get('creator_id')),
                    video_created_at=parse_date(item.get('video_created_at')),
                    views_count=int(item.get('views_count', 0)),
                    likes_count=int(item.get('likes_count', 0)),
                    comments_count=int(item.get('comments_count', 0)),
                    reports_count=int(item.get('reports_count', 0))
                ).on_conflict_do_nothing()
                await session.execute(v_stmt)

                snapshots = item.get('snapshots', [])
                if snapshots:
                    for snap in snapshots:
                        s_stmt = insert(VideoSnapshot).values(
                            id=str(snap.get('id')),
                            video_id=str(snap.get('video_id')),
                            views_count=int(snap.get('views_count', 0)),
                            likes_count=int(snap.get('likes_count', 0)),
                            comments_count=int(snap.get('comments_count', 0)),
                            reports_count=int(snap.get('reports_count', 0)),
                            delta_views_count=int(snap.get('delta_views_count', 0)),
                            delta_likes_count=int(snap.get('delta_likes_count', 0)),
                            delta_comments_count=int(snap.get('delta_comments_count', 0)),
                            delta_reports_count=int(snap.get('delta_reports_count', 0)),
                            created_at=parse_date(snap.get('created_at'))
                        ).on_conflict_do_nothing()
                        await session.execute(s_stmt)
                        
            await session.commit()
            print("--- ДАННЫЕ УСПЕШНО ЗАГРУЖЕНЫ В БАЗУ ---")
    except Exception as e:
        print(f"ОШИБКА ИМПОРТА: {e}")

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    try:
        async with async_session() as session:
            stmt = insert(User).values(
                telegram_id=message.from_user.id,
                username=message.from_user.username
            ).on_conflict_do_nothing()
            await session.execute(stmt)
            await session.commit()
    except Exception as e:
        print(f"ОШИБКА БД: {e}")
    
    await message.answer("Система активна. Какой у тебя вопрос по видео?")

@dp.message()
async def handle_query(message: types.Message):
    if not message.text:
        return
    
    try:
        response = await openai.ChatCompletion.acreate(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": PROMPT_SCHEMA},
                {"role": "user", "content": message.text}
            ],
            temperature=0
        )
        
        sql_query = response.choices[0].message.content.replace("```sql", "").replace("```", "").strip()
        print(f"SQL FROM LLM: {sql_query}")
        
        async with async_session() as session:
            result = await session.execute(text(sql_query))
            answer = result.scalar()
            if answer is None:
                answer = 0
            await message.answer(str(answer))
            
    except Exception as e:
        print(f"ОШИБКА ЗАПРОСА: {e}")
        await message.answer("Ошибка при обработке вопроса.")

async def main():
    await init_db()
    await import_data()
    print("🚨БОТ ЗАПУЩЕН🚨")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())