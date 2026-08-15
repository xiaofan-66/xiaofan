"""Personal document Q&A orchestration."""

from __future__ import annotations

from typing import Sequence

from personal_rag.config import Settings
from personal_rag.database import Database
from personal_rag.embeddings import Embedder
from personal_rag.generation import AnswerGenerator
from personal_rag.schemas import Citation, RAGResult
from personal_rag.vector_store import LocalVectorStore


NO_RECALL_MESSAGE = "当前资料中没有找到足够可靠的依据。你可以换一种问法，或先上传相关资料。"


class RAGService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        embedder: Embedder,
        generator: AnswerGenerator | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.embedder = embedder
        self.generator = generator or AnswerGenerator(settings)

    def ask(
        self,
        question: str,
        *,
        knowledge_base_id: str = "default",
        document_ids: Sequence[str] | None = None,
        conversation_id: str | None = None,
        top_k: int | None = None,
    ) -> RAGResult:
        normalized = " ".join(question.strip().split())
        if not normalized:
            raise ValueError("问题不能为空")
        if len(normalized) > self.settings.max_question_length:
            raise ValueError(f"问题不能超过 {self.settings.max_question_length} 个字符")
        if not self.database.get_knowledge_base(knowledge_base_id):
            raise ValueError("知识库不存在")

        conversation = self.database.get_conversation(conversation_id) if conversation_id else None
        if conversation and conversation["knowledge_base_id"] != knowledge_base_id:
            raise ValueError("对话不属于当前知识库")
        if not conversation:
            conversation = self.database.create_conversation(knowledge_base_id, normalized[:60])
        final_conversation_id = str(conversation["id"])
        history = self.database.list_messages(final_conversation_id, limit=20)

        vectors = self.embedder.encode([normalized])
        if not vectors:
            raise RuntimeError("问题向量生成失败")
        vector_store = LocalVectorStore(self.database, self.embedder.version)
        hits = vector_store.search(
            vectors[0],
            knowledge_base_id=knowledge_base_id,
            document_ids=document_ids,
            top_k=top_k or self.settings.top_k,
            score_threshold=self.settings.score_threshold,
        )

        self.database.add_message(final_conversation_id, "user", normalized)
        if not hits:
            self.database.add_message(final_conversation_id, "assistant", NO_RECALL_MESSAGE)
            return RAGResult(
                answer=NO_RECALL_MESSAGE,
                citations=[],
                conversation_id=final_conversation_id,
                retrieval_count=0,
                highest_score=None,
                answer_mode="no_recall",
                no_recall=True,
            )

        citations = [
            Citation(
                citation_id=index,
                document_id=hit.document_id,
                filename=hit.filename,
                page_number=hit.page_number,
                section_title=hit.section_title,
                snippet=(" ".join(hit.content.split())[:600]),
                score=hit.score,
            )
            for index, hit in enumerate(hits, start=1)
        ]
        generated = self.generator.generate(normalized, hits, history=history)
        citation_rows = [citation.as_dict() for citation in citations]
        self.database.add_message(final_conversation_id, "assistant", generated.answer, citation_rows)
        return RAGResult(
            answer=generated.answer,
            citations=citations,
            conversation_id=final_conversation_id,
            retrieval_count=len(hits),
            highest_score=max(hit.score for hit in hits),
            answer_mode=generated.mode,
            no_recall=False,
        )
