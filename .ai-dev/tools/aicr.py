#!/usr/bin/env python3
"""Aggregate role-based AICR JSON reports into a deterministic Markdown gate."""
import argparse
import json
import sys
from pathlib import Path

DEFAULT_POLICY = Path(__file__).parents[1] / "policies" / "review-policy.json"
DEFAULT_SCHEMA = Path(__file__).parents[1] / "schemas" / "review-report.schema.json"


def load_schema(path=DEFAULT_SCHEMA):
    schema = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("report schema must be a JSON object schema")
    try:
        root_properties = schema["properties"]
        report_schema = root_properties["findings"]["items"]
        report_properties = report_schema["properties"]
        for key in ("reviewer", "commit_sha", "findings"):
            if key not in root_properties or key not in schema.get("required", []):
                raise ValueError(f"report schema must require root property {key}")
        if not isinstance(report_schema.get("required"), list):
            raise ValueError("report schema finding required fields must be an array")
        for key in ("severity", "confidence"):
            if not isinstance(report_properties[key].get("enum"), list) or not report_properties[key]["enum"]:
                raise ValueError(f"report schema field {key} must define a non-empty enum")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed report schema: {exc}") from exc
    return schema


def validate_schema(instance, schema, path="$"):
    expected = schema.get("type")
    checks = {
        "object": lambda value: isinstance(value, dict),
        "array": lambda value: isinstance(value, list),
        "string": lambda value: isinstance(value, str),
        "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    }
    if expected in checks and not checks[expected](instance):
        raise ValueError(f"{path}: expected {expected}")
    if "enum" in schema and instance not in schema["enum"]:
        raise ValueError(f"{path}: value is not in allowed enum {schema['enum']}")
    if isinstance(instance, str) and len(instance) < schema.get("minLength", 0):
        raise ValueError(f"{path}: string is shorter than minLength")
    if isinstance(instance, int) and not isinstance(instance, bool) and instance < schema.get("minimum", instance):
        raise ValueError(f"{path}: integer is below minimum")
    if isinstance(instance, dict):
        missing = [key for key in schema.get("required", []) if key not in instance]
        if missing:
            raise ValueError(f"{path}: missing required properties: {', '.join(missing)}")
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                validate_schema(value, properties[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                raise ValueError(f"{path}: unexpected property {key}")
            elif isinstance(schema.get("additionalProperties"), dict):
                validate_schema(value, schema["additionalProperties"], f"{path}.{key}")
    if isinstance(instance, list) and isinstance(schema.get("items"), dict):
        for index, value in enumerate(instance):
            validate_schema(value, schema["items"], f"{path}[{index}]")


def load_policy(path=DEFAULT_POLICY):
    policy = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(policy, dict):
        raise ValueError("policy must be a JSON object")
    levels = policy.get("levels")
    blockers = policy.get("blocking_levels")
    score = policy.get("score")
    if not isinstance(levels, list) or not levels or not all(isinstance(x, str) and x for x in levels) or len(set(levels)) != len(levels):
        raise ValueError("policy levels must be a non-empty string array")
    if not isinstance(blockers, list) or not all(isinstance(x, str) for x in blockers) or not set(blockers) <= set(levels):
        raise ValueError("policy blocking_levels must be a subset of levels")
    if not isinstance(score, dict) or not isinstance(score.get("deductions"), dict):
        raise ValueError("policy score and deductions are required")
    if any(not isinstance(score.get(key), int) or isinstance(score.get(key), bool) for key in ("baseline", "floor")):
        raise ValueError("policy score baseline and floor must be integers")
    if score["floor"] < 0 or score["floor"] > score["baseline"]:
        raise ValueError("policy score floor must be between zero and baseline")
    if not set(levels) <= set(score["deductions"]) or any(not isinstance(score["deductions"][level], int) or isinstance(score["deductions"][level], bool) or score["deductions"][level] < 0 for level in levels):
        raise ValueError("policy deductions must define every severity level")
    confidence = policy.get("confidence_values")
    if not isinstance(confidence, list) or not confidence or not all(isinstance(x, str) and x for x in confidence) or len(set(confidence)) != len(confidence):
        raise ValueError("policy confidence_values must be a string array")
    return policy


def load_reports(paths, policy, schema, expected_commit=None, required_reviewers=(), reviewer_for=None):
    reports = []
    findings = []
    report_shas = set()
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        validate_schema(data, schema, str(path))
        if not isinstance(data.get("reviewer"), str) or not data["reviewer"].strip():
            raise ValueError(f"{path}: reviewer must be a non-empty string")
        if not isinstance(data.get("commit_sha"), str) or not data["commit_sha"].strip():
            raise ValueError(f"{path}: commit_sha must be a non-empty string")
        if len(data["commit_sha"]) != 40 or any(char not in "0123456789abcdef" for char in data["commit_sha"].lower()):
            raise ValueError(f"{path}: commit_sha must be a 40-character hexadecimal Git SHA")
        if expected_commit and data["commit_sha"] != expected_commit:
            raise ValueError(f"{path}: stale report for {data['commit_sha']}; expected {expected_commit}")
        report_shas.add(data["commit_sha"])
        reports.append((path, data))
        expected_reviewer = (reviewer_for or {}).get(str(path))
        if expected_reviewer and data["reviewer"] != expected_reviewer:
            raise ValueError(f"{path}: expected reviewer {expected_reviewer}, got {data['reviewer']}")
        for item in data["findings"]:
            if not isinstance(item, dict):
                raise ValueError(f"{path}: each finding must be an object")
            for key in ("id", "rule_id", "file", "evidence", "title", "impact", "recommendation"):
                if key in item and (not isinstance(item[key], str) or not item[key].strip()):
                    raise ValueError(f"{path}: finding {key} must be a non-empty string")
            if item["severity"] not in policy["levels"]:
                raise ValueError(f"{path}: unknown severity {item['severity']!r}")
            if item["confidence"] not in policy["confidence_values"]:
                raise ValueError(f"{path}: invalid confidence {item['confidence']!r}")
            if not isinstance(item["line"], int) or isinstance(item["line"], bool) or item["line"] < 1:
                raise ValueError(f"{path}: finding line must be a positive integer")
            item = dict(item)
            item["reviewers"] = [data["reviewer"]]
            findings.append(item)
    if len(report_shas) > 1:
        raise ValueError("reports contain different commit_sha values; rerun all reviewers on the same commit")
    reviewers = {data["reviewer"] for _, data in reports}
    missing_reviewers = sorted(set(required_reviewers) - reviewers)
    if missing_reviewers:
        raise ValueError(f"missing required reviewer reports: {', '.join(missing_reviewers)}")
    return reports, findings


def deduplicate(findings, levels):
    unique = {}
    for item in findings:
        key = (item["rule_id"], item["file"], item["line"])
        previous = unique.get(key)
        if previous is None:
            unique[key] = dict(item)
        else:
            previous["reviewers"] = sorted(set(previous.get("reviewers", [])) | set(item.get("reviewers", [])))
            if levels.index(item["severity"]) < levels.index(previous["severity"]):
                previous["severity"] = item["severity"]
            for field in ("evidence", "impact", "recommendation", "title"):
                values = [value.strip() for value in (previous.get(field, ""), item.get(field, "")) if value.strip()]
                previous[field] = "；另一个评审：".join(dict.fromkeys(values))
            previous["id"] = ";".join(sorted(set(previous.get("id", "").split(";") + item.get("id", "").split(";"))))
            confidence_rank = {"low": 0, "medium": 1, "high": 2}
            previous["confidence"] = min((previous["confidence"], item["confidence"]), key=confidence_rank.get)
    return list(unique.values())


def render(reports, findings, policy):
    levels = policy["levels"]
    findings = deduplicate(findings, levels)
    score_policy = policy["score"]
    score = max(score_policy["floor"], score_policy["baseline"] - sum(score_policy["deductions"][f["severity"]] for f in findings))
    blocked = any(f["severity"] in policy["blocking_levels"] for f in findings)
    shas = sorted({str(r.get("commit_sha", "unknown")) for _, r in reports})
    lines = ["# AICR 自动评审汇总", "", f"- 报告数：{len(reports)}", f"- Commit：{', '.join(shas)}", f"- 风险分：{score}/100", f"- 门禁：{'BLOCKED' if blocked else 'CLEAR（仍需 CI 与人工审批）'}", "", "## 发现", ""]
    if not findings:
        lines.append("未发现问题。此结果只表示本次 AICR 输入无发现，不代替 CI 或负责人审批。")
    for f in sorted(findings, key=lambda x: (levels.index(x["severity"]), x["file"], x["line"])):
        lines.extend([
            f"### [{f['severity']}] {f['title']} — {f['id']}",
            f"- 规则：`{f['rule_id']}`；置信度：{f['confidence']}",
            f"- 评审来源：{', '.join(f.get('reviewers', [])) or '未标注'}",
            f"- 位置：`{f['file']}:{f['line']}`",
            f"- 证据：{f['evidence']}",
            f"- 影响：{f['impact']}",
            f"- 建议：{f['recommendation']}", "",
        ])
    lines.extend(["## 最终验收边界", "", "本报告不能授予人工审批。只有 CI 全部通过、阻断发现关闭、所有受影响模块负责人审批当前提交后，MR 才可验收。", ""])
    return "\n".join(lines), blocked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", nargs="+", required=True, help="Agent JSON report paths")
    parser.add_argument("--out", required=True, help="Markdown output path")
    parser.add_argument("--policy", default=str(DEFAULT_POLICY), help="JSON policy path")
    parser.add_argument("--expected-commit", help="Fail unless every report targets this commit SHA")
    parser.add_argument("--require-reviewers", nargs="*", default=[], help="Reviewer ids that must be present")
    parser.add_argument("--reviewer-for", nargs="*", default=[], metavar="PATH=REVIEWER", help="Bind each report file to its required reviewer id")
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
        schema = load_schema()
        schema_properties = schema["properties"]["findings"]["items"]["properties"]
        severity_values = schema_properties["severity"]["enum"]
        confidence_values = schema_properties["confidence"]["enum"]
        if set(severity_values) != set(policy["levels"]):
            raise ValueError("policy levels and report schema severity enum differ")
        if set(confidence_values) != set(policy["confidence_values"]):
            raise ValueError("policy confidence values and report schema enum differ")
        reviewer_for = {}
        for binding in args.reviewer_for:
            if "=" not in binding:
                raise ValueError(f"invalid --reviewer-for binding {binding!r}; expected PATH=REVIEWER")
            path, reviewer = binding.rsplit("=", 1)
            if not path or not reviewer or path in reviewer_for:
                raise ValueError(f"invalid or duplicate --reviewer-for binding {binding!r}")
            reviewer_for[path] = reviewer
        reports, findings = load_reports(args.reports, policy, schema, args.expected_commit, args.require_reviewers, reviewer_for)
        text, blocked = render(reports, findings, policy)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out}; findings={len(deduplicate(findings, policy['levels']))}; gate={'BLOCKED' if blocked else 'CLEAR'}")
        return 1 if blocked else 0
    except (OSError, ValueError, json.JSONDecodeError, TypeError, KeyError, AttributeError) as exc:
        print(f"aicr: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
