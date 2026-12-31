#!/usr/bin/env python3
"""Validate question sets: schema, duplicates, and secret-pattern scan.

Anonymous fictional questions only. Fails (exit 1) on any problem so
GitHub Actions blocks merging a bad question set.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_PATTERNS = [
    r"password", r"secret", r"api[_-]?key", r"access[_-]?token",
    r"BEGIN [A-Z ]*PRIVATE KEY", r"github_pat_", r"ghp_[A-Za-z0-9]{20,}",
    r"[\w.+-]+@[\w-]+\.[\w.]+",  # email addresses
]
REQUIRED_QUESTION_FIELDS = [
    "id", "version", "field", "difficulty", "question",
    "choices", "answerIndex", "explanation", "relatedAbilities",
]


def fail(errors, msg):
    errors.append(msg)


def main():
    errors = []
    latest_path = ROOT / "latest.json"
    if not latest_path.exists():
        print("ERROR: latest.json not found")
        return 1
    latest = json.loads(latest_path.read_text(encoding="utf-8"))
    for key in ("questionSetId", "questionSetVersion", "questionsUrl"):
        if not latest.get(key):
            fail(errors, f"latest.json missing {key}")

    question_files = sorted((ROOT / "questions").glob("questions-*.json"))
    if not question_files:
        fail(errors, "no question set files under questions/")

    seen_ids = {}
    seen_questions = {}
    versions = set()
    for path in question_files:
        text = path.read_text(encoding="utf-8")
        for pat in SECRET_PATTERNS:
            if re.search(pat, text, re.IGNORECASE):
                fail(errors, f"{path.name}: secret-like pattern matched: {pat}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            fail(errors, f"{path.name}: invalid JSON: {e}")
            continue
        for key in ("schemaVersion", "questionSetId", "questionSetVersion", "questions"):
            if key not in data:
                fail(errors, f"{path.name}: missing {key}")
        version = data.get("questionSetVersion")
        versions.add(version)
        if version and f"questions-{version}.json" != path.name:
            fail(errors, f"{path.name}: filename does not match version {version}")
        questions = data.get("questions", [])
        if len(questions) < 5:
            fail(errors, f"{path.name}: fewer than 5 questions")
        for q in questions:
            for f in REQUIRED_QUESTION_FIELDS:
                if f not in q:
                    fail(errors, f"{path.name}: question {q.get('id')} missing {f}")
            choices = q.get("choices", [])
            if len(choices) < 2:
                fail(errors, f"{path.name}: question {q.get('id')} has <2 choices")
            ai = q.get("answerIndex")
            if not isinstance(ai, int) or not (0 <= ai < len(choices)):
                fail(errors, f"{path.name}: question {q.get('id')} answerIndex out of range")
            qid = q.get("id")
            if qid in seen_ids and seen_ids[qid] != path.name:
                # Same id across versions is allowed only if text is identical;
                # flag differing text as a duplicate/conflict.
                if seen_questions.get(qid) != q.get("question"):
                    fail(errors, f"duplicate id {qid} with different text in {path.name}")
            seen_ids[qid] = path.name
            seen_questions[qid] = q.get("question")

    if latest.get("questionSetVersion") not in versions:
        fail(errors, "latest.json version has no matching question set file")
    target = ROOT / latest.get("questionsUrl", "")
    if not target.exists():
        fail(errors, f"latest.json questionsUrl not found: {latest.get('questionsUrl')}")

    if errors:
        print("VALIDATION FAILED")
        for e in errors:
            print(" -", e)
        return 1
    print(f"VALIDATION OK: {len(question_files)} question set(s), "
          f"latest={latest.get('questionSetVersion')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
