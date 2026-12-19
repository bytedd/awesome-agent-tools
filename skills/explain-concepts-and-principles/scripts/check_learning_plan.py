#!/usr/bin/env python3
"""Check declared prerequisite order and teaching branch progress."""

import argparse
import json
import sys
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


def validate(plan, phase):
    if not isinstance(plan, dict):
        raise ValueError("The learning plan must be a JSON object")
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

    branch_ids = set()
    for branch in branches:
        branch_id = required_text(branch, "id", "branch")
        at = required_text(branch, "at", branch_id)
        required_text(branch, "question", branch_id)
        decision = required_text(branch, "decision", branch_id)
        if branch_id in branch_ids or branch_id in seen:
            raise ValueError(f"Duplicate branch ID: {branch_id}")
        branch_ids.add(branch_id)
        if decision not in BRANCH_STATES:
            raise ValueError(f"{branch_id}: invalid branch decision {decision}")
        if at not in positions:
            raise ValueError(f"{branch_id}: unknown branching topic {at}")
        if "resume" not in branch:
            raise ValueError(f"{branch_id}: resume is required (use null for the end)")

        resume = branch["resume"]
        if resume is not None and (not isinstance(resume, str) or resume not in positions):
            raise ValueError(f"{branch_id}: unknown resume topic {resume}")
        next_position = positions[at] + 1
        expected_resume = topics[next_position]["id"] if next_position < len(topics) else None
        if resume != expected_resume:
            expected = expected_resume if expected_resume is not None else "null (end of main line)"
            errors.append(f"{branch_id}: resume must be {expected} after {at}")
        if decision == "completed" and statuses[at] != "explained":
            errors.append(f"{branch_id}: completed before branching topic {at} is explained")
        if phase == "final" and decision == "unasked":
            errors.append(f"{branch_id}: ask the user in chat about this branch before delivery")
        if phase == "final" and decision == "accepted":
            errors.append(f"{branch_id}: accepted branch is not yet completed")

    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--phase", choices=("plan", "final"), default="plan")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        errors = validate(plan, args.phase)
    except (OSError, ValueError) as exc:
        print(f"Invalid learning plan: {exc}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(f"Learning plan passed ({args.phase})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
