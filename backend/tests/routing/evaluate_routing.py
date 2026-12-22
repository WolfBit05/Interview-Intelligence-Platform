
import json
import sys
import time
from pathlib import Path

# Make the backend's "app" package importable.
BACKEND_DIR = Path(__file__).resolve().parents[2]

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.llm.groq_client import (  # noqa: E402
    understand_query,
    resolve_explicit_sources,
)


DATASET_PATH = Path(__file__).with_name("routing_cases.json")
RESULTS_DIR = Path(__file__).with_name("results")

RESULTS_PATH = RESULTS_DIR / "routing_baseline_v1_1.json"

MODEL_NAME = "openai/gpt-oss-20b"


def load_dataset():
    with DATASET_PATH.open("r", encoding="utf-8") as file:
        dataset = json.load(file)

    if dataset.get("dataset_version") != "1.1":
        raise ValueError("Expected routing dataset version 1.1.")

    cases = dataset["cases"]
    case_ids = [case["id"] for case in cases]

    if len(cases) != 30:
        raise ValueError(f"Expected 30 cases, found {len(cases)}.")

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate test case IDs found.")

    required_fields = {
        "id",
        "question",
        "expected_intent",
        "expected_action",
        "required_categories",
        "optional_categories",
        "active_categories",
        "strict_sources",
    }

    for case in cases:
        missing = required_fields - case.keys()

        if missing:
            raise ValueError(
                f"{case['id']} is missing fields: {sorted(missing)}"
            )

        if case["strict_sources"] and "permitted_categories" not in case:
            raise ValueError(
                f"{case['id']} requires permitted_categories."
            )

    return dataset


def predict_action(plan):
    """Convert QueryPlan flags into a planner-level action."""

    if plan.needs_clarification:
        return "clarify"

    if plan.retrieval_required:
        return "retrieve"

    return "no_retrieval"


def create_current_effective_plan(question):
    """
    Reproduce the existing production wrapper's behaviour.

    Retains both raw and effective plans.
    Makes one Groq API call per case.
    """

    resolution = resolve_explicit_sources(question)

    raw_plan = understand_query(resolution.question)

    effective_plan = raw_plan.model_copy(deep=True)

    # Mirror the current understand_query_with_sources behaviour.
    if (
        resolution.explicit_categories
        and effective_plan.retrieval_required
    ):
        effective_plan.source_categories = (
            resolution.explicit_categories
        )

    return resolution, raw_plan, effective_plan


def plan_to_dict(plan):
    return {
        "intent": plan.intent,
        "retrieval_required": plan.retrieval_required,
        "source_categories": plan.source_categories,
        "search_queries": plan.search_queries,
        "needs_clarification": plan.needs_clarification,
        "clarification_question": plan.clarification_question,
    }


def calculate_accuracy(results, field):
    evaluable = [
        result
        for result in results
        if result.get(field) is not None
    ]

    if not evaluable:
        return {
            "correct": 0,
            "total": 0,
            "accuracy_percent": None,
        }

    correct = sum(
        result[field] is True
        for result in evaluable
    )

    return {
        "correct": correct,
        "total": len(evaluable),
        "accuracy_percent": round(
            correct / len(evaluable) * 100, 2
        ),
    }


def calculate_category_metrics(results):
    """
    Required recall:
        How many required categories were selected?

    Permitted precision:
        How many selected categories were permitted?

    Optional categories are permitted, not mandatory.
    """

    total_required = 0
    matched_required = 0

    total_selected = 0
    permitted_selected = 0

    optional_selected = 0
    unexpected_categories = 0

    evaluated_cases = 0

    for result in results:
        if result["status"] != "success":
            continue

        expected_action = result["expected"]["action"]

        # Only retrieval cases have meaningful planner category scope.
        # A05 is included because its planner should still select resume.
        if expected_action not in ("retrieve", "source_unavailable"):
            continue

        evaluated_cases += 1

        required = set(result["expected"]["required_categories"])
        optional = set(result["expected"]["optional_categories"])

        if result["expected"]["strict_sources"]:
            allowed = set(
                result["expected"]["permitted_categories"]
            )
        else:
            allowed = required | optional

        predicted = set(result["effective_plan"]["source_categories"])

        total_required += len(required)
        matched_required += len(required & predicted)

        total_selected += len(predicted)
        permitted_selected += len(predicted & allowed)

        optional_selected += len(predicted & optional)
        unexpected_categories += len(predicted - allowed)

    required_recall = (
        round(matched_required / total_required * 100, 2)
        if total_required else None
    )

    permitted_precision = (
        round(permitted_selected / total_selected * 100, 2)
        if total_selected else None
    )

    return {
        "evaluated_cases": evaluated_cases,
        "required_category_recall": {
            "matched": matched_required,
            "required": total_required,
            "recall_percent": required_recall,
        },
        "permitted_category_precision": {
            "permitted_selected": permitted_selected,
            "total_selected": total_selected,
            "precision_percent": permitted_precision,
        },
        "optional_category_selections": optional_selected,
        "unexpected_category_selections": unexpected_categories,
    }


def evaluate_case(case):
    started_at = time.perf_counter()

    expected = {
        "intent": case["expected_intent"],
        "action": case["expected_action"],
        "required_categories": case["required_categories"],
        "optional_categories": case["optional_categories"],
        "strict_sources": case["strict_sources"],
        "permitted_categories": case.get("permitted_categories", []),
    }

    result = {
        "id": case["id"],
        "question": case["question"],
        "expected": expected,
    }

    try:
        resolution, raw_plan, effective_plan = (
            create_current_effective_plan(case["question"])
        )

        latency_ms = round(
            (time.perf_counter() - started_at) * 1000,
            2,
        )

        predicted_action = predict_action(effective_plan)

        expected_action = case["expected_action"]

        # A source-unavailable case still expects the planner
        # to identify the source and request retrieval.
        planner_expected_action = (
            "retrieve"
            if expected_action == "source_unavailable"
            else expected_action
        )

        action_match = (
            predicted_action == planner_expected_action
        )

        intent_match = (
            effective_plan.intent == case["expected_intent"]
        )

        predicted_categories = set(
            effective_plan.source_categories
        )

        required_categories = set(
            case["required_categories"]
        )

        optional_categories = set(
            case["optional_categories"]
        )

        if case["strict_sources"]:
            permitted_categories = set(
                case["permitted_categories"]
            )
        else:
            permitted_categories = (
                required_categories | optional_categories
            )

        if predicted_action == "retrieve":
            required_categories_found = (
                required_categories <= predicted_categories
            )
        else:
            required_categories_found = None

        unexpected = sorted(
            predicted_categories - permitted_categories
        )

        source_restriction_match = (
            not unexpected
            if case["strict_sources"]
            else None
        )

        result.update({
            "status": "success",
            "latency_ms": latency_ms,

            "explicit_categories": (
                resolution.explicit_categories
            ),
            "cleaned_question": resolution.question,

            "raw_plan": plan_to_dict(raw_plan),
            "effective_plan": plan_to_dict(effective_plan),

            "predicted_action": predicted_action,
            "planner_expected_action": planner_expected_action,

            "intent_match": intent_match,
            "action_match": action_match,

            "required_categories_found": (
                required_categories_found
            ),

            "predicted_categories": sorted(
                predicted_categories
            ),

            "unexpected_categories": unexpected,

            "source_restriction_match": (
                source_restriction_match
            ),

            "optional_categories_selected": sorted(
                predicted_categories & optional_categories
            ),

            "inconsistent_plan": (
                effective_plan.needs_clarification
                and effective_plan.retrieval_required
            ),
        })

    except Exception as exc:
        latency_ms = round(
            (time.perf_counter() - started_at) * 1000,
            2,
        )

        result.update({
            "status": "error",
            "latency_ms": latency_ms,
            "error": f"{type(exc).__name__}: {exc}",
            "intent_match": None,
            "action_match": None,
            "required_categories_found": None,
            "source_restriction_match": None,
        })

        print(f"[ERROR] {case['id']}: {exc}")

    else:
        print(
            f"[SUCCESS] {case['id']} | "
            f"Intent: {intent_match} | "
            f"Action: {action_match} | "
            f"Required sources: {required_categories_found} | "
            f"Latency: {latency_ms} ms"
        )

    return result


def build_summary(results):
    successful = [
        result
        for result in results
        if result["status"] == "success"
    ]

    latencies = [
        result["latency_ms"]
        for result in successful
    ]

    strict_cases = [
        result
        for result in results
        if result["expected"]["strict_sources"]
    ]

    return {
        "total_cases": len(results),
        "successful_cases": len(successful),
        "failed_cases": len(results) - len(successful),

        "intent_accuracy": calculate_accuracy(
            results, "intent_match"
        ),

        "planner_action_accuracy": calculate_accuracy(
            results, "action_match"
        ),

        "required_category_accuracy": calculate_accuracy(
            results, "required_categories_found"
        ),

        "strict_source_compliance": calculate_accuracy(
            results, "source_restriction_match"
        ),

        "category_metrics": calculate_category_metrics(results),

        "average_latency_ms": (
            round(sum(latencies) / len(latencies), 2)
            if latencies else None
        ),

        "strict_source_cases": len(strict_cases),

        "source_unavailable_cases": sum(
            result["expected"]["action"] == "source_unavailable"
            for result in results
        ),

        "inconsistent_plans": sum(
            result.get("inconsistent_plan", False)
            for result in results
        ),
    }


def main():
    dataset = load_dataset()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("QUERY ROUTING BASELINE EVALUATION")
    print("=" * 70)

    print(f"Dataset version: {dataset['dataset_version']}")
    print(f"Total cases: {len(dataset['cases'])}")
    print(f"Model: {MODEL_NAME}")
    print("Execution: sequential")
    print("-" * 70)

    results = []

    for case in dataset["cases"]:
        results.append(evaluate_case(case))

    summary = build_summary(results)

    report = {
        "dataset_version": dataset["dataset_version"],
        "model": MODEL_NAME,
        "evaluation_type": "planner_baseline",
        "summary": summary,
        "results": results,
    }

    with RESULTS_PATH.open("w", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print("\n" + "=" * 70)
    print("BASELINE SUMMARY")
    print("=" * 70)

    print(json.dumps(summary, indent=2))

    print(f"\nDetailed report: {RESULTS_PATH}")


if __name__ == "__main__":
    main()
