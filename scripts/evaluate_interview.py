"""Opt-in paid Gemini evaluation using synthetic personas only (never production DB)."""

import argparse
import json
import os
import time
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

from app.core.config import get_settings
from app.core.errors import DomainError
from app.integrations import interview_model

CASES = {
    "detailed": {
        "experience": ["도서관에서 자료 정리를 맡았어요. 지금도 화분 분갈이는 자신 있어요."],
        "strengths": ["화분 분갈이를 잘해요."],
        "interests": ["요즘 수채화에 관심이 있어요."],
        "can_share": ["책 표지를 보수하는 방법을 이웃에게 알려주고 싶어요."],
        "want_to_learn": ["태블릿으로 그림 그리는 법을 배우고 싶어요."],
        "activity_goals": ["동네 분들과 모여 책을 읽고 이야기를 나누고 싶어요."],
    },
    "brief": {
        "experience": ["가게요.", "문구점에서 재고 관리를 했어요."],
        "strengths": ["분류요.", "물건을 종류별로 정리하는 걸 잘해요."],
        "interests": ["수채화요."],
        "can_share": ["아직 모르겠어요."],
        "want_to_learn": ["우쿨렐레를 배우고 싶어요."],
        "activity_goals": ["이웃과 함께 수채화를 그리고 싶어요."],
    },
    "correction_skip": {
        "experience": ["가구를 만드는 일을 했어요."],
        "strengths": [None],
        "interests": ["산책을 좋아해요."],
        "can_share": ["그건 말하고 싶지 않아요."],
        "want_to_learn": [
            "기타를 배우려 했는데, 지금은 우쿨렐레를 배우고 싶어요. 기타는 아니에요."
        ],
        "activity_goals": [
            "이웃과 산책하고 싶어요. 혼자 조용히 걷는 것보다 대화하며 걷는 게 좋아요."
        ],
    },
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--resume-from", type=Path, help="Resume this script's synthetic report")
    parser.add_argument("--summary-only", action="store_true", help="Recheck a saved transcript")
    parser.add_argument("--retries", type=int, choices=range(3), default=0)
    parser.add_argument("--max-calls", type=int, default=40)
    parser.add_argument("--timeout", type=int, help="Diagnostic override; default uses app timeout")
    parser.add_argument("--allow-paid", action="store_true")
    args = parser.parse_args()
    if not args.allow_paid:
        parser.error("Explicit --allow-paid is required")
    if args.summary_only and not args.resume_from:
        parser.error("--summary-only requires --resume-from")
    os.environ["INTERVIEW_PROVIDER"] = "gemini"
    os.environ["GEMINI_INTERVIEW_MODEL"] = args.model
    get_settings.cache_clear()
    if not get_settings().gemini_api_key:
        parser.error("GEMINI_API_KEY is not configured")
    report = {
        "model": args.model,
        "synthetic_only": True,
        "timeout_override": args.timeout,
        "calls": [],
        "cases": [],
    }
    if args.resume_from:
        report = json.loads(args.resume_from.read_text(encoding="utf-8"))
        if report.get("model") != args.model or report.get("synthetic_only") is not True:
            parser.error("Resume requires a synthetic report for the same model")
        report["timeout_override"] = args.timeout
    original = interview_model.urlopen

    def measured(request, timeout):
        if len(report["calls"]) >= args.max_calls:
            raise RuntimeError("Evaluation call limit reached")
        started = time.monotonic()
        entry = {"case": name}
        report["calls"].append(entry)
        try:
            with original(request, timeout=args.timeout or timeout) as response:
                raw = response.read()
                entry["status"] = response.status
            decoded = json.loads(raw)
            entry["model_version"] = decoded.get("modelVersion")
            entry["usage"] = decoded.get("usageMetadata")
            return BytesIO(raw)
        except HTTPError as error:
            entry["status"] = error.code
            message = json.loads(error.read()).get("error", {}).get("message", "")
            entry["error"] = message.replace(
                get_settings().gemini_api_key.get_secret_value(), "[redacted]"
            )
            raise
        except OSError:
            entry["status"] = "transport_error"
            raise
        finally:
            entry["seconds"] = round(time.monotonic() - started, 2)

    interview_model.urlopen = measured
    args.output.parent.mkdir(parents=True, exist_ok=True)
    selected = args.case or list(CASES)
    for name in selected:
        result = next((case for case in report["cases"] if case["name"] == name), None)
        if result is None:
            result = {"name": name, "turns": [], "status": "running"}
            report["cases"].append(result)
        elif result["status"] == "complete" and not args.summary_only:
            continue
        result["status"] = "running"
        result.pop("error", None)
        result.pop("draft", None)
        counts = dict.fromkeys(interview_model.TOPICS, 0)
        for turn in result["turns"]:
            counts[turn["question"]["key"].partition(".")[0]] += 1
        correction_sent = any("정정할게요" in (turn["answer"] or "") for turn in result["turns"])

        def invoke(function):
            for attempt in range(args.retries + 1):
                try:
                    return function(result["turns"])
                except DomainError:
                    if attempt == args.retries:
                        raise
                    result["request_retries"] = result.get("request_retries", 0) + 1
                    time.sleep(2 ** (attempt + 1))

        try:
            if args.summary_only and not result["turns"]:
                raise RuntimeError("Saved nonempty turns required")
            while True:
                question = None if args.summary_only else invoke(interview_model.next_question)
                if question is None:
                    result["draft"] = invoke(interview_model.summarize)
                    result["status"] = "complete"
                    break
                if len(result["turns"]) >= interview_model.MAX_QUESTIONS:
                    raise RuntimeError("Question limit exceeded")
                topic = question["key"].partition(".")[0]
                answers = CASES[name][topic]
                answer = answers[min(counts[topic], len(answers) - 1)]
                if (
                    name == "correction_skip"
                    and counts["experience"] > 0
                    and not correction_sent
                    and answer is not None
                ):
                    answer = (
                        "앞서 말씀을 정정할게요. 가구 제작이 아니라 가구 배송을 했어요. " + answer
                    )
                    correction_sent = True
                counts[topic] += 1
                result["turns"].append({"question": question, "answer": answer})
                print(
                    json.dumps(
                        {"case": name, "turn": len(result["turns"]), "topic": topic},
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
        except DomainError as error:
            result.update(status="failed", error=error.code)
        except RuntimeError as error:
            result.update(status="failed", error=str(error))
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {"case": name, "status": result["status"], "calls": len(report["calls"])},
                ensure_ascii=False,
            ),
            flush=True,
        )
        if len(report["calls"]) >= args.max_calls:
            break
    completed = {case["name"] for case in report["cases"] if case["status"] == "complete"}
    if set(selected) - completed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
