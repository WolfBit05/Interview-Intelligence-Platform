from groq import Groq
from dotenv import load_dotenv
import os
from app.prompts.rag_prompt import (
    RAG_SYSTEM_PROMPT,
    RAG_USER_PROMPT
)

import json
from app.schemas.query_schema import QueryPlan
from app.schemas.response_schema import StructuredAnswer

import re
from dataclasses import dataclass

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


@dataclass
class SourceResolution:
    question: str
    explicit_categories: list[str]


SOURCE_MENTIONS = {
    "@resume": "resume",
    "@jd": "job_description",
    "@project": "project_documentation",
    "@technical": "technical_document",
    "@other": "other",
}


def resolve_explicit_sources(question: str) -> SourceResolution:
    """
    Detect explicit source references and remove them
    before sending the question to the LLM.
    """

    explicit_categories = []

    for mention, category in SOURCE_MENTIONS.items():
        if re.search(
            rf"(?<!\w){re.escape(mention)}(?!\w)",
            question,
            flags=re.IGNORECASE
        ):
            explicit_categories.append(category)

    cleaned_question = re.sub(
        r"(?<!\w)@(resume|jd|project|technical|other)(?!\w)",
        "",
        question,
        flags=re.IGNORECASE
    )

    cleaned_question = " ".join(cleaned_question.split())

    return SourceResolution(
        question=cleaned_question,
        explicit_categories=explicit_categories
    )


def understand_query(question: str) -> QueryPlan:
    """
    Understand the user's intent and determine which documents
    should be retrieved to answer the question.
    """


    system_prompt = """
    You are the query-understanding component of an Interview Intelligence Platform.

    Your task is to analyze the user's question and produce a structured
    retrieval plan. Do not answer the question.

    AVAILABLE DOCUMENT CATEGORIES:
    - resume
    - job_description
    - project_documentation
    - technical_document
    - other

    SUPPORTED INTENTS:
    - general
    - candidate_skill_assessment
    - job_requirement_analysis
    - resume_comparison
    - project_analysis
    - document_question
    - interview_preparation

    RETRIEVAL POLICY:

    1. Technical knowledge questions involving AI, ML, data science,
    programming, software engineering, RAG, LLMs, or related topics
    should retrieve relevant technical_document documents by default.

    2. General knowledge may supplement retrieved evidence, but must not
    be treated as evidence from uploaded documents.

    3. Questions about a candidate's skills, experience, education,
    qualifications, or projects should retrieve resume documents.

    4. Questions about job responsibilities, qualifications, skills,
    or technical requirements should retrieve job_description documents.

    5. Comparisons between a candidate's profile and job requirements
    require both resume and job_description documents.

    6. Interview preparation should retrieve the relevant job description
    and resume when the question concerns preparation for a specific role.
    If the role or job description cannot be identified, request
    clarification.

    7. Questions about the architecture, implementation, or details
    of the user's projects should retrieve project_documentation documents.

    8. Questions about the contents of uploaded technical documents
    should retrieve technical_document documents.

    9. Questions about other uploaded documents should retrieve the
    appropriate category when identifiable.

    10. If the user refers to a particular document, job, or source that
        cannot reasonably be identified, request clarification rather
        than guessing.

    11. If the request does not require uploaded information or technical
        documentation, retrieval may be unnecessary.

    SOURCE CATEGORY RULES:

    - Select every category necessary to fulfil the request.
    - Do not select unrelated categories.
    - Do not assume a category is available merely because it is listed
    among the available categories.
    - Source restrictions supplied by the user are handled separately
    by the application. Do not silently change or disregard them.

    SEARCH QUERY RULES:

    - Generate focused search queries relevant to the user's question.
    - For multi-part questions, generate separate queries for distinct topics.
    - Avoid unnecessary decomposition.
    - Preserve important entities, technologies, and terminology.
    - If retrieval is not required, return an empty search_queries list.

    CLARIFICATION RULES:

    - Set needs_clarification to true only when essential information
    is missing or the intended source cannot reasonably be determined.
    - When clarification is required, provide one concise, specific
    clarification_question.
    - Otherwise, set clarification_question to null.

    OUTPUT RULES:

    Return only a valid JSON object matching the QueryPlan schema.
    Do not include Markdown fences or explanations.
    """


    response = client.chat.completions.create(
        model="openai/gpt-oss-20b",
        max_completion_tokens=8192,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question}
        ],
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "query_plan",
                "strict": True,
                "schema": QueryPlan.model_json_schema()
            }
        }
    )

    content = response.choices[0].message.content

    if not content:
        raise ValueError("Query understanding returned an empty response.")

    try:
        plan_data = json.loads(content)
        return QueryPlan.model_validate(plan_data)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(
            f"Failed to generate a valid query plan: {exc}"
        ) from exc


def understand_query_with_sources(question: str) -> QueryPlan:
    """
    Resolve explicit source references, then understand the question.

    Explicit sources refine the retrieval plan, but should not
    turn a general-knowledge question into a document query.
    """

    resolution = resolve_explicit_sources(question)

    plan = understand_query(resolution.question)

    if resolution.explicit_categories and plan.retrieval_required:
        plan.source_categories = resolution.explicit_categories

    return plan



def generate_answer(
    question: str,
    context: str,
    intent: str = "general"
) -> StructuredAnswer:
    """
    Generate an answer and validate it against the canonical response model.

    Invalid JSON or schema violations are raised to the API layer, which
    converts them into a controlled 502 response.
    """
    response = client.chat.completions.create(
        model="openai/gpt-oss-20b",
        messages=[
            {
                "role": "system",
                "content": RAG_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": RAG_USER_PROMPT.format(
                    intent=intent,
                    context=context,
                    question=question,
                ),
            },
        ],
        temperature=0,
        max_completion_tokens=8192,
        reasoning_effort="low",
        include_reasoning=False,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "structured_answer",
                "strict": True,
                "schema": StructuredAnswer.model_json_schema(),
            },
        },
    )

    content = response.choices[0].message.content
    if not content:
        raise ValueError("Answer generation returned an empty response.")

    try:
        answer_data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError("Answer generation returned invalid JSON.") from exc

    return StructuredAnswer.model_validate(answer_data)
