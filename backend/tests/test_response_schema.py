import pytest
from pydantic import ValidationError

from app.schemas.response_schema import StructuredAnswer


def test_general_response_contract():
    answer = StructuredAnswer.model_validate({
        "response_type": "general",
        "presentation": "conversational",
        "answer": "A direct answer.",
        "requirements": [],
        "summary": None,
        "recommendations": [],
    })

    assert answer.response_type == "general"
    assert answer.answer == "A direct answer."


def test_requirements_analysis_accepts_jd_assessments():
    answer = StructuredAnswer.model_validate({
        "response_type": "requirements_analysis",
        "presentation": "structured",
        "answer": "The JD identifies the following requirements.",
        "requirements": [{
            "id": 1,
            "requirement": "Python experience",
            "assessment": "identified",
            "evidence": [{
                "classification": "direct",
                "filename": "Role.pdf",
                "chunk_id": 2,
                "description": "Python is listed in the required skills.",
            }],
            "explanation": "The requirement is explicitly listed.",
            "recommendation": None,
        }],
        "summary": None,
        "recommendations": [],
    })

    assert answer.requirements[0].assessment == "identified"


def test_resume_comparison_accepts_candidate_assessments():
    answer = StructuredAnswer.model_validate({
        "response_type": "resume_comparison",
        "presentation": "structured",
        "answer": "The resume demonstrates some requirements.",
        "requirements": [{
            "id": 1,
            "requirement": "Python experience",
            "assessment": "satisfied",
            "evidence": [{
                "classification": "direct",
                "filename": "Resume.pdf",
                "chunk_id": 4,
                "description": "Python project experience is described.",
            }],
            "explanation": "Direct evidence supports the requirement.",
            "recommendation": None,
        }],
        "summary": None,
        "recommendations": [],
    })

    assert answer.requirements[0].assessment == "satisfied"


def test_assessment_from_wrong_response_family_is_rejected():
    with pytest.raises(ValidationError):
        StructuredAnswer.model_validate({
            "response_type": "requirements_analysis",
            "presentation": "structured",
            "answer": "JD analysis.",
            "requirements": [{
                "id": 1,
                "requirement": "Python experience",
                "assessment": "satisfied",
                "evidence": [],
                "explanation": "Invalid assessment family.",
                "recommendation": None,
            }],
            "summary": None,
            "recommendations": [],
        })


def test_general_response_cannot_contain_requirement_items():
    with pytest.raises(ValidationError):
        StructuredAnswer.model_validate({
            "response_type": "general",
            "presentation": "conversational",
            "answer": "A direct answer.",
            "requirements": [{
                "id": 1,
                "requirement": "Python",
                "assessment": None,
                "evidence": [],
                "explanation": "Not allowed in a general response.",
                "recommendation": None,
            }],
            "summary": None,
            "recommendations": [],
        })


def test_strict_json_schema_requires_every_top_level_field():
    schema = StructuredAnswer.model_json_schema()

    assert set(schema["properties"]) == set(schema["required"])
