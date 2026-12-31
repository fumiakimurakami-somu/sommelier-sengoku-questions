"""Validate public question sets without logging input values."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {"財務", "資本政策", "M&A", "経営戦略", "交渉"}
PATTERNS = {
    "メール": r"[\w.+%-]{1,128}@[\w.-]+\.[a-z]{2,}",
    "電話": r"(?<!\d)(?:0|\+81[- ]?(?:\(0\))?)[- (]*[1-9]\d{0,3}[- )]*\d{1,4}[- ]?\d{4}(?!\d)",
    "認証情報": (r"(?:api[_ -]?key|password|secret|access[_ -]?token|bearer)"
                 r"[\s:=]+[^\s]+|(?:sk-|gh[pousr]_|github_pat_|AIza|AKIA|ASIA|xox[baprs]-)"
                 r"[\w-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}


def require(condition, message):
    if not condition:
        print("NG:", message, file=sys.stderr)
        raise SystemExit(1)


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSONキー重複")
    return obj


def scan(value, location):
    if isinstance(value, dict):
        for key, item in value.items():
            scan(key, location)
            if re.fullmatch(r"api[_ -]?key|password|secret|access[_ -]?token", key, re.I):
                require(False, location + " 認証情報の疑い")
            scan(item, location)
    elif isinstance(value, list):
        for index, item in enumerate(value, 1):
            scan(item, f"{location}[{index}]")
    elif isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value)
        for kind, pattern in PATTERNS.items():
            require(not re.search(pattern, normalized, re.I), f"{location} {kind}の疑い")


def invalid_constant(_):
    raise ValueError()


def read_json(path, label):
    require(path.is_file() and not path.is_symlink(), label + " ファイル不正")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object,
                      parse_constant=invalid_constant)
    scan(data, label)
    return data


def validate(base):
    require(not (ROOT / "questions").is_symlink(), "問題ディレクトリ不正")
    diff = subprocess.run(
        ["git", "diff", "--quiet", "--no-renames", "--diff-filter=MDT", base,
         "--", "questions/*.json"], cwd=ROOT, stderr=subprocess.DEVNULL)
    require(diff.returncode == 0, "過去版の変更・削除、または比較元の取得失敗")
    schema = read_json(ROOT / "schema/question-set.schema.json", "Schema")
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    latest = read_json(ROOT / "latest.json", "latest")
    require(latest.get("manifestType") == "question_set_latest", "manifestType不正")
    found = False
    for index, path in enumerate(sorted((ROOT / "questions").rglob("*.json")), 1):
        label = f"問題セット#{index}"
        data = read_json(path, label)
        require(validator.is_valid(data), label + " Schema不適合")
        version = data["questionSetVersion"]
        require(version and path == ROOT / "questions" / f"questions-{version}.json",
                label + " 版とファイル名が不一致")
        questions = data["questions"]
        require(len(data["fields"]) == 5 and set(data["fields"]) == FIELDS
                and {q["field"] for q in questions} == FIELDS, label + " 5分野不一致")
        ids = set()
        for number, question in enumerate(questions, 1):
            item = f"{label} 第{number}問"
            key = question["id"].strip()
            require(key and key not in ids, item + " ID空欄・重複")
            ids.add(key)
            require(0 <= question["answerIndex"] < len(question["choices"]),
                    item + " 正解番号範囲外")
        if latest.get("questionsUrl") == path.relative_to(ROOT).as_posix():
            found = True
            for key in ("questionSetId", "questionSetVersion", "schemaVersion"):
                require(data[key] and latest.get(key) == data[key], "latest不一致 " + key)
        print(f"OK {label} {len(ids)}問")
    require(found, "latest参照先不正")
    print("OK latest")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="origin/main")
    try:
        validate(parser.parse_args().base)
    except Exception:
        # Parser and schema exceptions can contain raw data.
        sys.exit("NG: JSON形式・必須項目・スキーマ・実行環境を確認してください")
