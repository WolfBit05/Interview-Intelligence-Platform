from groq import Groq
from dotenv import load_dotenv
import os
from app.prompts.rag_prompt import (
    RAG_SYSTEM_PROMPT,
    RAG_USER_PROMPT
)
load_dotenv()

client = Groq(
    api_key=os.getenv("GROQ_API_KEY")
)


def decompose_query(question: str) -> list[str]:
    """
    Split a multi-part question into focused retrieval queries.
    Return the original question if decomposition fails.
    """
    response = client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[
            {
                "role": "system",
                "content": (
                    "You create focused search queries for a document "
                    "retrieval system. Split a question into independent "
                    "searchable subquestions only when it covers multiple "
                    "distinct topics. Preserve the user's intent. "
                    "Return one query per line, without numbering, "
                    "bullets, explanations, or headings. "
                    "For a single-topic question, return the original "
                    "question unchanged."
                )
            },
            {
                "role": "user",
                "content": question
            }
        ],
        temperature=0
    )

    content = response.choices[0].message.content

    if not content:
        return [question]

    queries = [
        line.strip().lstrip("-•0123456789. ").strip()
        for line in content.splitlines()
        if line.strip()
    ]

    return queries or [question]


def generate_answer(
        question:str,
        context: str
        ) -> str:

    response = client.chat.completions.create(
        model="openai/gpt-oss-20b",

        messages=[
            {
                "role": "system",
                "content": RAG_SYSTEM_PROMPT
            },

            {
                "role": "user",
                "content": RAG_USER_PROMPT.format(
                    context=context,
                    question=question
                )
            }
        ]
    )

    return response.choices[0].message.content