"""
RAG module — MOD-022 AI Search.

Orchestrates natural-language provider search with:
- Intent parsing (LLM)
- Web search for vague queries
- Semantic review retrieval (pgvector)
- Context building
- Provider ranking + LLM synthesis
"""
