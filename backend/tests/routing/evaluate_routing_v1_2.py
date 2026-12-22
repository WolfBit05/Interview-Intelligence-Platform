import argparse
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
BASELINE_PATH = RESULTS_DIR / "routing_baseline_v1_1.json"
RESULTS_PATH = RESULTS_DIR / "routing_evaluation_v1_2.json"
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
        "id", "question", "expected_intent", "expected_action",
        "required_categories", "optional_categories",
        "active_categories", "strict_sources",
    }

    for case in cases:
        missing = required_fields - case.keys()
        if missing:
            raise ValueError(
                f"{case['id']} is missing fields: {sorted(missing)}"
            )
        if case["strict_sources"] and "permitted_categories" not in case:
            raise ValueError(f"{case['id']} requires permitted_categories.")

    return dataset


def predict_action(plan):
    if plan["needs_clarification"]:
        return "clarify"
    if plan["retrieval_required"]:
        return "retrieve"
    return "no_retrieval"


def create_current_effective_plan(question):
    """Mirror the current production wrapper without changing its policy."""
    resolution = resolve_explicit_sources(question)
    raw_plan = understand_query(resolution.question)
    effective_plan = raw_plan.model_copy(deep=True)

    # Deliberately mirrors current production behaviour for baseline testing.
    if resolution.explicit_categories and effective_plan.retrieval_required:
        effective_plan.source_categories = resolution.explicit_categories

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


def expected_planner_action(expected_action):
    # Source availability is checked by the application, not the planner.
    return "retrieve" if expected_action == "source_unavailable" else expected_action


def annotate_result(result, case):
    """Recalculate all deterministic scores from a saved or fresh raw plan."""
    expected_action = case["expected_action"]
    planner_expected = expected_planner_action(expected_action)
    plan = result["effective_plan"]
    predicted_action = predict_action(plan)

    required = set(case["required_categories"])
    optional = set(case["optional_categories"])
    predicted = set(plan["source_categories"])

    if case["strict_sources"]:
        permitted = set(case["permitted_categories"])
    else:
        permitted = required | optional

    # Required-source success is false when retrieval was skipped.
    if planner_expected in ("retrieve",):
        required_found = (
            predicted_action == "retrieve" and required <= predicted
        )
    else:
        required_found = None

    unexpected = sorted(predicted - permitted)
    strict_scope_match = (
        not unexpected if case["strict_sources"] else None
    )

    clarification_expected = expected_action == "clarify"
    clarification_predicted = predicted_action == "clarify"

    result.update({
        "expected": {
            "intent": case["expected_intent"],
            "action": expected_action,
            "planner_action": planner_expected,
            "required_categories": case["required_categories"],
            "optional_categories": case["optional_categories"],
            "strict_sources": case["strict_sources"],
            "permitted_categories": case.get("permitted_categories", []),
        },
        "predicted_action": predicted_action,
        "planner_expected_action": planner_expected,
        "intent_match": plan["intent"] == case["expected_intent"],
        "action_match": predicted_action == planner_expected,
        "required_categories_found": required_found,
        "predicted_categories": sorted(predicted),
        "unexpected_categories": unexpected,
        "source_restriction_match": strict_scope_match,
        "clarification_expected": clarification_expected,
        "clarification_predicted": clarification_predicted,
        "clarification_match": clarification_expected == clarification_predicted,
        "inconsistent_plan": (
            bool(plan["needs_clarification"])
            and bool(plan["retrieval_required"])
        ),
    })
    return result


def ratio(correct, total):
    return {
        "correct": correct,
        "total": total,
        "accuracy_percent": round(correct / total * 100, 2) if total else None,
    }


def calculate_category_metrics(results):
    total_required = matched_required = 0
    total_selected = permitted_selected = 0
    optional_selected = unexpected_count = 0
    expected_retrieval_cases = retrieval_cases = required_complete_cases = 0

    for result in results:
        if result.get("status") != "success":
            continue

        expected_action = result["expected"]["planner_action"]
        if expected_action != "retrieve":
            continue

        expected_retrieval_cases += 1
        required = set(result["expected"]["required_categories"])
        optional = set(result["expected"]["optional_categories"])
        permitted = (
            set(result["expected"]["permitted_categories"])
            if result["expected"]["strict_sources"]
            else required | optional
        )

        # A planner that clarifies or skips retrieval has selected no usable
        # retrieval categories for this expected-retrieval case.
        predicted = (
            set(result["effective_plan"]["source_categories"])
            if result["predicted_action"] == "retrieve"
            else set()
        )

        if result["predicted_action"] == "retrieve":
            retrieval_cases += 1
        if required <= predicted:
            required_complete_cases += 1

        total_required += len(required)
        matched_required += len(required & predicted)
        total_selected += len(predicted)
        permitted_selected += len(predicted & permitted)
        optional_selected += len(predicted & optional)
        unexpected_count += len(predicted - permitted)

    return {
        "expected_retrieval_cases": expected_retrieval_cases,
        "actual_retrieval_cases": retrieval_cases,
        "required_category_case_coverage": ratio(
            required_complete_cases, expected_retrieval_cases
        ),
        "required_category_recall": {
            "matched": matched_required,
            "required": total_required,
            "recall_percent": (
                round(matched_required / total_required * 100, 2)
                if total_required else None
            ),
        },
        "permitted_category_precision": {
            "permitted_selected": permitted_selected,
            "total_selected": total_selected,
            "precision_percent": (
                round(permitted_selected / total_selected * 100, 2)
                if total_selected else None
            ),
        },
        "optional_category_selections": optional_selected,
        "unexpected_category_selections": unexpected_count,
    }


def calculate_clarification_metrics(results):
    successful = [r for r in results if r.get("status") == "success"]
    expected_clarifications = [
        r for r in successful if r["clarification_expected"]
    ]
    predicted_clarifications = [
        r for r in successful if r["clarification_predicted"]
    ]
    true_positives = sum(
        r["clarification_expected"] and r["clarification_predicted"]
        for r in successful
    )

    return {
        "expected_clarifications": len(expected_clarifications),
        "predicted_clarifications": len(predicted_clarifications),
        "clarification_recall": ratio(
            true_positives, len(expected_clarifications)
        ),
        "clarification_precision": ratio(
            true_positives, len(predicted_clarifications)
        ),
        "clarification_decision_accuracy": ratio(
            sum(r["clarification_match"] for r in successful),
            len(successful),
        ),
    }


def build_summary(results):
    successful = [r for r in results if r.get("status") == "success"]
    latencies = [
        r["latency_ms"] for r in successful if r.get("latency_ms") is not None
    ]
    strict_cases = [
        r for r in successful if r["expected"]["strict_sources"]
    ]

    return {
        "total_cases": len(results),
        "successful_cases": len(successful),
        "failed_cases": len(results) - len(successful),
        "intent_accuracy": ratio(
            sum(r["intent_match"] for r in successful), len(successful)
        ),
        "planner_action_accuracy": ratio(
            sum(r["action_match"] for r in successful), len(successful)
        ),
        "strict_source_scope_compliance": ratio(
            sum(r["source_restriction_match"] is True for r in strict_cases),
            len(strict_cases),
        ),
        "clarification_metrics": calculate_clarification_metrics(results),
        "category_metrics": calculate_category_metrics(results),
        "average_latency_ms": (
            round(sum(latencies) / len(latencies), 2) if latencies else None
        ),
        "strict_source_cases": len(strict_cases),
        "source_unavailable_cases": sum(
            r.get("expected", {}).get("action") == "source_unavailable"
            for r in results
        ),
        "inconsistent_plans": sum(
            bool(r.get("inconsistent_plan")) for r in successful
        ),
    }


def score_existing_report(dataset):
    """Re-score saved model outputs; makes zero LLM/API calls."""
    if not BASELINE_PATH.exists():
        raise FileNotFoundError(f"Saved baseline not found: {BASELINE_PATH}")

    with BASELINE_PATH.open("r", encoding="utf-8") as file:
        old_report = json.load(file)

    cases_by_id = {case["id"]: case for case in dataset["cases"]}
    old_results = old_report.get("results", [])

    if len(old_results) != len(cases_by_id):
        raise ValueError(
            "Saved report and dataset have different case counts. "
            "Refusing to silently score a partial/mismatched report."
        )

    rescored = []
    seen_ids = set()
    for old_result in old_results:
        case_id = old_result["id"]
        if case_id not in cases_by_id or case_id in seen_ids:
            raise ValueError(f"Unexpected or duplicate result ID: {case_id}")
        seen_ids.add(case_id)

        result = dict(old_result)
        if result.get("status") == "success":
            # Existing v1.1 reports already store effective_plan as a dict.
            annotate_result(result, cases_by_id[case_id])
        else:
            result["expected"] = {
                "intent": cases_by_id[case_id]["expected_intent"],
                "action": cases_by_id[case_id]["expected_action"],
                "planner_action": expected_planner_action(
                    cases_by_id[case_id]["expected_action"]
                ),
                "required_categories": cases_by_id[case_id]["required_categories"],
                "optional_categories": cases_by_id[case_id]["optional_categories"],
                "strict_sources": cases_by_id[case_id]["strict_sources"],
                "permitted_categories": cases_by_id[case_id].get(
                    "permitted_categories", []
                ),
            }
            result.setdefault("intent_match", None)
            result.setdefault("action_match", None)
            result.setdefault("source_restriction_match", None)
            result.setdefault("clarification_expected", None)
            result.setdefault("clarification_predicted", None)
            result.setdefault("clarification_match", None)
        rescored.append(result)

    report = {
        "dataset_version": dataset["dataset_version"],
        "model": old_report.get("model", MODEL_NAME),
        "evaluation_type": "planner_baseline_rescored_no_api_calls",
        "source_report": str(BASELINE_PATH.name),
        "summary": build_summary(rescored),
        "results": rescored,
    }
    return report


def run_fresh_evaluation(dataset):
    results = []
    cases_by_id = {case["id"]: case for case in dataset["cases"]}

    for case in dataset["cases"]:
        started_at = time.perf_counter()
        result = {"id": case["id"], "question": case["question"]}
        try:
            resolution, raw_plan, effective_plan = (
                create_current_effective_plan(case["question"])
            )
            latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
            result.update({
                "status": "success",
                "latency_ms": latency_ms,
                "explicit_categories": resolution.explicit_categories,
                "cleaned_question": resolution.question,
                "raw_plan": plan_to_dict(raw_plan),
                "effective_plan": plan_to_dict(effective_plan),
            })
            annotate_result(result, case)
            print(
                f"[SUCCESS] {case['id']} | "
                f"Intent: {result['intent_match']} | "
                f"Action: {result['action_match']} | "
                f"Required sources: {result['required_categories_found']} | "
                f"Latency: {latency_ms} ms"
            )
        except Exception as exc:
            result.update({
                "status": "error",
                "latency_ms": round(
                    (time.perf_counter() - started_at) * 1000, 2
                ),
                "error": f"{type(exc).__name__}: {exc}",
                "intent_match": None,
                "action_match": None,
                "required_categories_found": None,
                "source_restriction_match": None,
                "clarification_expected": None,
                "clarification_predicted": None,
                "clarification_match": None,
            })
            print(f"[ERROR] {case['id']}: {exc}")
        results.append(result)

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate query routing, or rescore a saved baseline."
    )
    parser.add_argument(
        "--score-existing",
        action="store_true",
        help="Recalculate v1.1 metrics from the saved report without API calls.",
    )
    args = parser.parse_args()

    dataset = load_dataset()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("QUERY ROUTING EVALUATION")
    print("=" * 70)
    print(f"Dataset version: {dataset['dataset_version']}")

    if args.score_existing:
        report = score_existing_report(dataset)
        print("Mode: score existing v1.1 report (no Groq calls)")
    else:
        print(f"Total cases: {len(dataset['cases'])}")
        print(f"Model: {MODEL_NAME}")
        print("Mode: fresh sequential planner evaluation (30 Groq calls)")
        results = run_fresh_evaluation(dataset)
        report = {
            "dataset_version": dataset["dataset_version"],
            "model": MODEL_NAME,
            "evaluation_type": "planner_baseline_v1_2",
            "summary": build_summary(results),
            "results": results,
        }

    with RESULTS_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\n" + "=" * 70)
    print("EVALUATION SUMMARY")
    print("=" * 70)
    print(json.dumps(report["summary"], indent=2))
    print(f"\nDetailed report: {RESULTS_PATH}")


if __name__ == "__main__":
    main()
