#!/usr/bin/env python3
"""Check declared prerequisite order and teaching branch progress."""

import argparse
import json
import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path


TOPIC_STATES = {"planned", "explained"}
BRANCH_STATES = {"unasked", "asked", "deferred", "accepted", "completed"}


def required_text(record, key, context):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context}: {key} must be nonempty text")
    return value


def string_list(value, context):
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{context} must be a list of nonempty strings")
    if len(value) != len(set(value)):
        raise ValueError(f"{context} contains duplicate entries")
    return value


def records(value, context):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{context} must be a list of objects")
    return value


def choice(record, key, allowed, context, default=None):
    value = record.get(key, default)
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{context}.{key}: expected one of {', '.join(sorted(allowed))}")
    return value


def check_resume(point, targets, context):
    if point is None:
        return
    if not isinstance(point, dict):
        raise ValueError(f"{context}: expected a recovery point or null")
    target = required_text(point, "topic", context)
    if target not in targets:
        raise ValueError(f"{context}: unknown or forward resume target {target}")
    for key in ("question", "last_result", "next_action"):
        required_text(point, key, context)


def check_directory(meta, topics, errors):
    if not isinstance(meta, dict):
        raise ValueError("meta must be an object")
    order = {}

    def visit(nodes):
        for node in records(nodes, "meta.sections/children"):
            section = required_text(node, "id", "section")
            if section in order:
                raise ValueError(f"Duplicate section id: {section}")
            order[section] = len(order)
            visit(node.get("children", []))

    visit(meta.get("sections"))
    last = -1
    for topic in topics:
        section = required_text(topic, "section_id", topic["id"])
        if section not in order:
            errors.append(f"{topic['id']}: missing section {section}")
        elif order[section] < last:
            errors.append(f"{topic['id']}: section {section} out of order")
        else:
            last = order[section]


def check_project(plan, topics, phase, errors):
    partial = choice(plan, "scope", {"full", "partial"}, "plan", "full") == "partial"
    if partial:
        required_text(plan, "limitations", "plan")
    required_text(plan, "case", "plan")
    required_text(plan, "source", "plan")
    sources = {}
    for item in records(plan.get("evidence"), "evidence"):
        key = required_text(item, "id", "evidence")
        if key in sources:
            raise ValueError(f"Duplicate evidence id: {key}")
        sources[key] = choice(item, "kind", {"source", "instruction", "run", "author"}, key)
        required_text(item, "ref", key)

    for topic in topics:
        name = topic["id"]
        refs = string_list(topic.get("evidence", []), f"{name}.evidence")
        if not refs:
            if partial:
                required_text(topic, "unknown", name)
            else:
                errors.append(f"{name}: missing evidence")
        for ref in refs:
            if ref not in sources:
                errors.append(f"{name}: unknown evidence {ref}")
        if topic.get("design", {}).get("basis") == "author":
            if not any(sources.get(ref) == "author" for ref in refs):
                errors.append(f"{name}: author motivation requires author evidence")

    ids = {topic["id"] for topic in topics}
    kinds = set()
    for idx, trace in enumerate(records(plan.get("traces", []), "traces")):
        context = f"traces[{idx}]"
        kinds.add(choice(trace, "kind", {"normal", "contrast", "failure"}, context))
        # Execution paths can revisit a step, unlike the teaching dependency graph.
        steps = trace.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"{context}.steps must be a nonempty list")
        for step in steps:
            if not isinstance(step, str) or step not in ids:
                errors.append(f"{context}: unknown step {step}")
        if phase == "final" or "result" in trace:
            required_text(trace, "result", context)
    if phase == "final" and not partial:
        if "normal" not in kinds or not kinds.intersection({"contrast", "failure"}):
            errors.append("traces: need a normal path and a contrast or failure path")
        if not any("design" in topic for topic in topics):
            errors.append("project: missing a key design decision")


def check_v2(plan, topics, ids, phase, errors):
    mode = choice(plan, "mode", {"concept", "system", "project"}, "plan")
    if mode != "project" and "scope" in plan:
        raise ValueError("scope applies only to project plans")
    requires = {topic["id"]: topic["requires"] for topic in topics}
    try:
        TopologicalSorter(requires).prepare()
    except CycleError as exc:
        errors.append("prerequisite cycle: " + " -> ".join(exc.args[1]))

    for topic in topics:
        name = topic["id"]
        required_text(topic, "question", name)
        if topic["status"] == "explained":
            required_text(topic, "answer", name)
        if "depth" in topic:
            choice(topic, "depth", {"intuition", "mechanism", "walkthrough"}, name)
        understanding = choice(topic, "understanding", {"unknown", "confirmed", "needs_help"},
                               name, "unknown")
        if understanding == "confirmed":
            required_text(topic, "confirmation", name)
        if understanding == "needs_help" and phase == "final":
            errors.append(f"{name}: needs_help, explain the missing prerequisite")
        if "design" in topic:
            design = topic["design"]
            if not isinstance(design, dict):
                raise ValueError(f"{name}.design must be an object")
            for key in ("baseline", "limit", "mechanism", "alternative", "cost"):
                required_text(design, key, f"{name}.design")
            choice(design, "basis", {"author", "inference", "hypothesis"}, f"{name}.design")

    for relation in records(plan.get("relations", []), "relations"):
        choice(relation, "kind", {"progression", "parallel", "alternative"}, "relation")
        for key in ("from", "to"):
            target = required_text(relation, key, "relation")
            if target not in ids:
                errors.append(f"relation: unknown topic {target}")
    if mode == "project":
        check_project(plan, topics, phase, errors)


def validate(plan, phase, meta=None):
    if not isinstance(plan, dict):
        raise ValueError("The learning plan must be a JSON object")
    version = plan.get("version", 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError(f"Unsupported version: {version}")
    if meta is not None and (version != 2 or plan.get("output_format") != "html"):
        raise ValueError("--meta requires a v2 HTML plan")
    required_text(plan, "goal", "plan")
    output_format = plan.get("output_format")
    if output_format is not None and (
        not isinstance(output_format, str) or not output_format.strip()
    ):
        raise ValueError("output_format must be nonempty text or null before selection")
    known = set(string_list(plan.get("known"), "known"))
    topics = records(plan.get("topics"), "topics")
    branches = records(plan.get("branches"), "branches")
    if not topics:
        raise ValueError("The plan must contain at least one topic")

    errors = []
    if phase == "final" and output_format is None:
        errors.append("output_format: user has not selected an output format")
    seen = known.copy()
    taught = known.copy()
    positions = {}
    statuses = {}

    for position, topic in enumerate(topics):
        topic_id = required_text(topic, "id", "topic")
        required_text(topic, "title", topic_id)
        prerequisites = string_list(topic.get("requires"), f"{topic_id}.requires")
        status = required_text(topic, "status", topic_id)
        if topic_id in seen:
            raise ValueError(f"Duplicate or already-known topic ID: {topic_id}")
        if status not in TOPIC_STATES:
            raise ValueError(f"{topic_id}: invalid topic status {status}")

        for dependency in prerequisites:
            if dependency not in seen:
                errors.append(f"{topic_id}: prerequisite {dependency} is missing or appears later")
            elif status == "explained" and dependency not in taught:
                errors.append(f"{topic_id}: prerequisite {dependency} is not yet explained")

        positions[topic_id] = position
        statuses[topic_id] = status
        seen.add(topic_id)
        if status == "explained":
            taught.add(topic_id)
        elif phase == "final":
            errors.append(f"{topic_id}: planned topic is not yet explained")

    if version == 2:
        check_v2(plan, topics, positions, phase, errors)
        if meta is not None:
            check_directory(meta, topics, errors)

    branch_ids = set()
    for branch in branches:
        branch_id = required_text(branch, "id", "branch")
        at = required_text(branch, "at", branch_id)
        required_text(branch, "question", branch_id)
        decision = required_text(branch, "decision", branch_id)
        if branch_id in branch_ids or branch_id in seen:
            raise ValueError(f"Duplicate branch ID: {branch_id}")
        if decision not in BRANCH_STATES:
            raise ValueError(f"{branch_id}: invalid branch decision {decision}")
        if at not in positions:
            raise ValueError(f"{branch_id}: unknown branching topic {at}")
        if "resume" not in branch:
            raise ValueError(f"{branch_id}: resume is required (use null for the end)")

        resume = branch["resume"]
        if version == 2:
            # An inner detour can return to an earlier branch or the same topic.
            check_resume(resume, positions.keys() | branch_ids, f"{branch_id}.resume")
            if decision == "accepted" and resume is None and "planned" in statuses.values():
                errors.append(f"{branch_id}: resume required while main topics remain")
        else:
            if resume is not None and (not isinstance(resume, str) or resume not in positions):
                raise ValueError(f"{branch_id}: unknown resume topic {resume}")
            next_position = positions[at] + 1
            expected_resume = topics[next_position]["id"] if next_position < len(topics) else None
            if resume != expected_resume:
                expected = expected_resume if expected_resume is not None else "null (end of main line)"
                errors.append(f"{branch_id}: resume must be {expected} after {at}")
        branch_ids.add(branch_id)
        if version == 1 and decision == "completed" and statuses[at] != "explained":
            errors.append(f"{branch_id}: completed before branching topic {at} is explained")
        if phase == "final" and decision == "unasked":
            errors.append(f"{branch_id}: ask the user in chat about this branch before delivery")
        if phase == "final" and decision == "accepted":
            errors.append(f"{branch_id}: accepted branch is not yet completed")

    if version == 2 and plan.get("checkpoint") is not None:
        check_resume(plan["checkpoint"], positions.keys() | branch_ids, "checkpoint")
        if phase == "final":
            errors.append("checkpoint: unfinished detour, resume the lesson first")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--phase", choices=("plan", "final"), default="plan")
    parser.add_argument("--meta", type=Path, help="Cross-check v2 topic order against HTML navigation")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        meta = json.loads(args.meta.read_text(encoding="utf-8")) if args.meta else None
        if args.meta and not isinstance(meta, dict):
            raise ValueError("meta must be an object")
        errors = validate(plan, args.phase, meta)
    except (OSError, ValueError) as exc:
        print(f"Invalid learning plan: {exc}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    if plan.get("version") == 2 and plan.get("scope") == "partial":
        print(f"部分分析 ({args.phase}): {plan['limitations']}")
    else:
        print(f"Learning plan passed ({args.phase})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
