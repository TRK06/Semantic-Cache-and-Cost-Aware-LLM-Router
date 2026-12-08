"""Persistent, tenant-isolated conversations with explicit multi-turn context.

Follow-up turns are composed on the backend from stored messages. Cache reuse is
intentionally bypassed for contextual turns because the correct answer depends on
the transcript, not only on the current text. The first turn of a brand-new
conversation can still use the normal exact-cache path.
"""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from sqlalchemy import select, func
from app.config import get_settings
from app.database.connection import session_factory
from app.database.models import Conversation, ConversationMessage
from app.schemas.request import QueryRequest

def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None

def message_payload(message: ConversationMessage) -> dict:
    return {
        'id': message.id,
        'conversation_id': message.conversation_id,
        'role': message.role,
        'content': message.content,
        'request_id': message.request_id,
        'execution': message.execution or {},
        'created_at': _iso(message.created_at),
    }

def conversation_payload(row: Conversation) -> dict:
    return {
        'id': row.id,
        'title': row.title,
        'preview': row.preview,
        'message_count': row.message_count,
        'created_at': _iso(row.created_at),
        'updated_at': _iso(row.updated_at),
    }

class ConversationNotFound(KeyError):
    pass

class ConversationService:
    def __init__(self, query_service=None):
        self.query_service=query_service

    @staticmethod
    def _title_for(query: str) -> str:
        title=' '.join(query.split())
        return (title[:57]+'...') if len(title)>60 else (title or 'New chat')

    async def create(self, tenant: str, title: str | None = None) -> dict:
        now=datetime.now(timezone.utc)
        row=Conversation(id=str(uuid.uuid4()),tenant_id=tenant,
                         title=(title.strip() if title and title.strip() else 'New chat'),
                         preview=None,message_count=0,created_at=now,updated_at=now)
        async with session_factory()() as session:
            session.add(row); await session.commit()
        return conversation_payload(row)

    async def list(self, tenant: str, search: str | None = None, limit: int = 50, offset: int = 0) -> dict:
        limit=max(1,min(100,int(limit))); offset=max(0,int(offset))
        filters=[Conversation.tenant_id==tenant]
        if search:
            needle=f'%{search.strip().lower()}%'
            filters.append(func.lower(Conversation.title).like(needle) | func.lower(func.coalesce(Conversation.preview,'')).like(needle))
        async with session_factory()() as session:
            total=int((await session.execute(select(func.count(Conversation.id)).where(*filters))).scalar() or 0)
            rows=(await session.execute(select(Conversation).where(*filters)
                  .order_by(Conversation.updated_at.desc()).limit(limit).offset(offset))).scalars().all()
        return {'items':[conversation_payload(row) for row in rows],'total':total,'limit':limit,'offset':offset}

    async def _owned(self, session, tenant: str, conversation_id: str) -> Conversation:
        row=await session.get(Conversation,conversation_id)
        if row is None or row.tenant_id!=tenant:
            raise ConversationNotFound(conversation_id)
        return row

    async def get(self, tenant: str, conversation_id: str) -> dict:
        async with session_factory()() as session:
            row=await self._owned(session,tenant,conversation_id)
            messages=(await session.execute(select(ConversationMessage)
                      .where(ConversationMessage.conversation_id==conversation_id,
                             ConversationMessage.tenant_id==tenant)
                      .order_by(ConversationMessage.created_at.asc(),ConversationMessage.id.asc()))).scalars().all()
        return {**conversation_payload(row),'messages':[message_payload(item) for item in messages]}

    async def rename(self, tenant: str, conversation_id: str, title: str) -> dict:
        clean=' '.join(title.split())[:200]
        if not clean:
            raise ValueError('Conversation title cannot be empty')
        async with session_factory()() as session:
            row=await self._owned(session,tenant,conversation_id)
            row.title=clean; row.updated_at=datetime.now(timezone.utc)
            await session.commit()
        return conversation_payload(row)

    async def delete(self, tenant: str, conversation_id: str) -> bool:
        async with session_factory()() as session:
            row=await self._owned(session,tenant,conversation_id)
            messages=(await session.execute(select(ConversationMessage)
                      .where(ConversationMessage.conversation_id==conversation_id,
                             ConversationMessage.tenant_id==tenant))).scalars().all()
            for message in messages:
                await session.delete(message)
            await session.delete(row)
            await session.commit()
        return True

    def _build_context(self, messages: list[ConversationMessage], question: str) -> tuple[str, dict]:
        cfg=get_settings()
        if not messages:
            return question, {'included':False,'message_count':0,'cache_bypassed_for_context':False}
        window=messages[-cfg.conversation_context_messages:] if cfg.conversation_context_messages else []
        transcript=[]; used=0
        for message in reversed(window):
            role='User' if message.role=='user' else 'Assistant'
            text=' '.join((message.content or '').split())
            if len(text)>2500:
                text=text[:2500]+'...'
            line=f'{role}: {text}'
            if used+len(line)+1>cfg.conversation_context_max_chars:
                break
            transcript.append(line); used+=len(line)+1
        transcript.reverse()
        body='\n'.join(transcript)
        prompt=(f'Conversation transcript (most recent turns):\n{body}\n\n'
                f'Current user question:\n{question}\n\n'
                'Answer the current user question using the conversation transcript when relevant.')
        return prompt, {'included':True,'message_count':len(transcript),
                        'cache_bypassed_for_context':True,
                        'context_max_chars':cfg.conversation_context_max_chars}

    async def add_message(self, tenant: str, conversation_id: str, body) -> dict:
        if self.query_service is None:
            raise RuntimeError('Query service is not configured')
        now=datetime.now(timezone.utc)
        async with session_factory()() as session:
            conversation=await self._owned(session,tenant,conversation_id)
            prior=(await session.execute(select(ConversationMessage)
                   .where(ConversationMessage.conversation_id==conversation_id,
                          ConversationMessage.tenant_id==tenant)
                   .order_by(ConversationMessage.created_at.desc(),ConversationMessage.id.desc())
                   .limit(get_settings().conversation_context_messages))).scalars().all()
            prior=list(reversed(prior))
            user_message=ConversationMessage(id=str(uuid.uuid4()),conversation_id=conversation_id,
                tenant_id=tenant,role='user',content=body.query,execution={},created_at=now)
            session.add(user_message)
            if conversation.title=='New chat':
                conversation.title=self._title_for(body.query)
            conversation.preview=' '.join(body.query.split())[:500]
            conversation.message_count=int(conversation.message_count or 0)+1
            conversation.updated_at=now
            await session.commit()
            await session.refresh(user_message)

        contextual, context_meta=self._build_context(prior,body.query)
        use_cache=bool(body.use_cache and not context_meta['included'])
        request=QueryRequest(query=contextual,query_preview=body.query,conversation_id=conversation_id,
            metadata={},knowledge_base_version=body.knowledge_base_version,use_cache=use_cache,
            quality=body.quality,routing_strategy=body.routing_strategy,max_cost_usd=body.max_cost_usd)
        result=await self.query_service.run(request,tenant)
        execution={**result,'conversation_context':context_meta}

        async with session_factory()() as session:
            conversation=await self._owned(session,tenant,conversation_id)
            assistant_message=ConversationMessage(id=str(uuid.uuid4()),conversation_id=conversation_id,
                tenant_id=tenant,role='assistant',content=result.get('answer',''),
                request_id=result.get('request_id'),execution=execution,
                created_at=datetime.now(timezone.utc))
            session.add(assistant_message)
            conversation.message_count=int(conversation.message_count or 0)+1
            conversation.updated_at=datetime.now(timezone.utc)
            await session.commit()
            await session.refresh(assistant_message)
            # Refresh the user message in this session so its payload is complete.
            user_message=await session.get(ConversationMessage,user_message.id)
        return {'conversation':conversation_payload(conversation),
                'user_message':message_payload(user_message),
                'assistant_message':message_payload(assistant_message),
                'execution':execution}
