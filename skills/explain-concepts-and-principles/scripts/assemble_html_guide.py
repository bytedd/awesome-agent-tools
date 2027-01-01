#!/usr/bin/env python3
"""Assemble section/demo fragments into one offline HTML guide and validate it.

Supports two modes:
1. Template-managed mode (--meta meta.json): automatically uses assets/html-guide-template.html
   so the model never needs to read or rewrite the 20KB CSS/JS template.
2. Explicit skeleton mode (--skeleton skeleton.html): for custom skeletons, appending to
   existing HTML files, or standalone validation (--check).
"""

import argparse
from html import escape as html_escape
from html.parser import HTMLParser
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SECTION_RE = re.compile(r"<!--\s*GUIDE:SECTION:([A-Za-z0-9_-]+)(\?)?\s*-->")
DEMO_MARKER_RE = re.compile(r"/\*\s*GUIDE:DEMOS\s*\*/")
SECTION_TAG_RE = re.compile(r"<section\b[^>]*\bid\s*=\s*([\"'])(.*?)\1[^>]*>", re.S | re.I)
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)
SRC_ATTR_RE = re.compile(r"\bsrc\s*=", re.I)
CODE_BLOCK_RE = re.compile(r"<(?:pre|code)\b[^>]*>.*?</(?:pre|code)>", re.S | re.I)
EXTERNAL_RESOURCE_RE = re.compile(
    r"(?:<script\b[^>]*\bsrc\s*=\s*[\"']https?://"
    r"|<link\b[^>]*\bhref\s*=\s*[\"']https?://"
    r"|<(?:img|iframe|source|video|audio)\b[^>]*\bsrc\s*=\s*[\"']https?://"
    r"|url\(\s*[\"']?https?://)",
    re.I,
)
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
SKIP_DOM_TAGS = {"script", "style", "pre", "code"}


def build_skeleton_from_meta(meta_path, template_path, errors):
    """Build an in-memory HTML skeleton from meta.json + built-in template."""
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"Cannot read meta JSON {meta_path}: {exc}")
        return ""
    try:
        tpl = template_path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"Cannot read template {template_path}: {exc}")
        return ""

    if not isinstance(meta, dict):
        errors.append("meta.json must be a JSON object")
        return ""
    title = str(meta.get("title") or "").strip()
    brand = str(meta.get("brand") or title).strip()
    subtitle = str(meta.get("subtitle") or "").strip()
    reader_start = str(meta.get("reader_start") or "").strip()
    sections = meta.get("sections")
    if not title:
        errors.append("meta.json: 'title' is required")
    if not reader_start:
        errors.append("meta.json: 'reader_start' is required")
    if not isinstance(sections, list) or not sections:
        errors.append("meta.json: 'sections' must be a non-empty list")
    if errors:
        return ""

    nav_items = []
    main_placeholders = [
        f'  <div class="reader-start"><strong>读者起点</strong><span>{html_escape(reader_start)}</span></div>'
    ]
    def render_nav_nodes(nodes, indent, path_prefix, is_root=False):
        items = []
        for idx, node in enumerate(nodes):
            if not isinstance(node, dict) or not node.get("id") or not node.get("title"):
                errors.append(f"meta.json: {path_prefix}[{idx}] requires 'id' and 'title'")
                continue
            nid = str(node["id"]).strip()
            ntitle = html_escape(str(node["title"]).strip())
            current_attr = ' aria-current="location"' if (is_root and idx == 0) else ""
            children = node.get("children") or []
            if children:
                sub_html = render_nav_nodes(children, indent + "    ", f"{path_prefix}[{idx}].children")
                items.append(
                    f'{indent}<li>\n'
                    f'{indent}  <a href="#{html_escape(nid)}"{current_attr}>{ntitle}</a>\n'
                    f'{indent}  <ul class="nav-sublist">\n{sub_html}\n{indent}  </ul>\n'
                    f'{indent}</li>'
                )
            else:
                items.append(f'{indent}<li><a href="#{html_escape(nid)}"{current_attr}>{ntitle}</a></li>')
        return "\n".join(items)

    nav_body = render_nav_nodes(sections, "      ", "sections", is_root=True)
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict) or not sec.get("id"):
            continue
        sec_id = str(sec["id"]).strip()
        frag_ids = sec.get("fragments") or [sec_id]
        for fid in frag_ids:
            main_placeholders.append(f"  <!-- GUIDE:SECTION:{fid} -->")

    if errors:
        return ""

    nav_html = '<ul class="nav-list">\n' + nav_body + "\n    </ul>"
    main_html = '<main class="main">\n' + "\n".join(main_placeholders) + "\n</main>"

    html = re.sub(r"<title>.*?</title>", f"<title>{html_escape(title)}</title>", tpl, count=1, flags=re.S)
    html = re.sub(r'<div class="brand">.*?</div>', f'<div class="brand">{html_escape(brand)}</div>', html, count=1, flags=re.S)
    html = re.sub(r'<div class="subtitle">.*?</div>', f'<div class="subtitle">{html_escape(subtitle)}</div>', html, count=1, flags=re.S)
    html = re.sub(
        r"<!-- TEMPLATE:NAV_START -->.*?<!-- TEMPLATE:NAV_END -->",
        lambda _: nav_html,
        html,
        count=1,
        flags=re.S,
    )
    html = re.sub(
        r'<aside class="reader-start">.*?</aside>',
        f'<aside class="reader-start"><strong>读者起点</strong><span>{html_escape(reader_start)}</span></aside>',
        html,
        count=1,
        flags=re.S,
    )
    html = re.sub(r'<main class="main">.*?</main>', lambda _: main_html, html, count=1, flags=re.S)

    extra_css = str(meta.get("extra_css") or "").strip()
    if extra_css:
        html = html.replace("</style>", f"\n{extra_css}\n</style>", 1)

    # Replace template's inline sample `const demos = { ... };` with placeholder
    m_demos = DEMOS_OBJECT_RE.search(html)
    if m_demos:
        end_idx = find_object_literal_end(html, m_demos.end())
        if end_idx != -1:
            html = html[: m_demos.end()] + "\n      /* GUIDE:DEMOS */\n  " + html[end_idx:]

    return html


def find_object_literal_end(text, start_after_brace):
    """Return index of matching '}' for an object literal starting at start_after_brace, or -1."""
    depth = 1
    i = start_after_brace
    n = len(text)
    while i < n and depth > 0:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            end = text.find("\n", i + 2)
            i = n if end == -1 else end + 1
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


class GuideHTMLScanner(HTMLParser):
    """Parse real DOM elements while skipping script/style/pre/code blocks."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.anchor_hrefs = []
        self.has_sidebar = False
        self.demos = {}
        self._skip_stack = []
        self._demo_stack = []
        self._actor_stack = []
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        is_void = tag_l in VOID_TAGS
        if not is_void:
            self._depth += 1

        if self._skip_stack:
            if tag_l in SKIP_DOM_TAGS and not is_void:
                self._skip_stack.append((tag_l, self._depth))
            return

        if tag_l in SKIP_DOM_TAGS and not is_void:
            self._skip_stack.append((tag_l, self._depth))
            return

        attr_map = dict(attrs)
        el_id = attr_map.get("id")
        if el_id is not None and el_id != "":
            self.ids.append(el_id)

        href = attr_map.get("href")
        if href and href.startswith("#") and len(href) > 1:
            self.anchor_hrefs.append(href[1:])

        classes = (attr_map.get("class") or "").split()
        if "sidebar" in classes:
            self.has_sidebar = True

        demo_key = attr_map.get("data-demo")
        if demo_key:
            self.demos.setdefault(
                demo_key,
                {"actors": set(), "uis": set(), "packet_actors": set(), "has_packet": False},
            )
            if not is_void:
                self._demo_stack.append((tag_l, self._depth, demo_key))

        if self._demo_stack:
            cur_demo = self.demos[self._demo_stack[-1][2]]
            actor = attr_map.get("data-actor")
            if actor:
                cur_demo["actors"].add(actor)
                if not is_void:
                    self._actor_stack.append((tag_l, self._depth, actor))
            ui_name = attr_map.get("data-ui")
            if ui_name:
                cur_demo["uis"].add(ui_name)
                if ui_name == "packet":
                    cur_demo["has_packet"] = True
                    if self._actor_stack:
                        cur_demo["packet_actors"].add(self._actor_stack[-1][2])

    def handle_endtag(self, tag):
        tag_l = tag.lower()
        if tag_l in VOID_TAGS:
            return
        if self._skip_stack and self._skip_stack[-1] == (tag_l, self._depth):
            self._skip_stack.pop()
        if self._actor_stack and self._actor_stack[-1][:2] == (tag_l, self._depth):
            self._actor_stack.pop()
        if self._demo_stack and self._demo_stack[-1][:2] == (tag_l, self._depth):
            self._demo_stack.pop()
        if self._depth > 0:
            self._depth -= 1


def load_sections(skeleton, sections_dir, errors, warnings):
    matches = list(SECTION_RE.finditer(skeleton))
    used_files = set()
    chunks = []
    cursor = 0

    for match in matches:
        section_id, optional = match.group(1), bool(match.group(2))
        fragment_path = sections_dir / f"{section_id}.html"
        chunks.append(skeleton[cursor:match.start()])
        cursor = match.end()

        if not fragment_path.is_file():
            if optional:
                continue
            errors.append(f"Missing section fragment: {fragment_path}")
            continue

        used_files.add(fragment_path.name)
        fragment = fragment_path.read_text(encoding="utf-8").strip()
        tag = SECTION_TAG_RE.search(fragment)
        if not tag:
            errors.append(f'{fragment_path.name}: must contain a <section id="{section_id}"> element')
        elif tag.group(2) != section_id:
            errors.append(
                f"{fragment_path.name}: root <section> id is '{tag.group(2)}', expected '{section_id}'"
            )
        fragment_no_code = CODE_BLOCK_RE.sub("", fragment).lower()
        forbidden = [t for t in ("<html", "<head", "<style", "<script", "<link") if t in fragment_no_code]
        if forbidden:
            quoted = ", ".join(f"'{t}>'" for t in forbidden)
            errors.append(
                f"{fragment_path.name}: fragments must not contain {quoted}; "
                "keep shared styles and scripts in the template/skeleton"
            )
        line_count = fragment.count("\n") + 1
        if line_count > 450 or len(fragment.encode("utf-8")) > 40000:
            warnings.append(
                f"{fragment_path.name}: {line_count} lines / "
                f"{len(fragment.encode('utf-8')) // 1024} KiB exceeds the ~300-400 line budget; "
                "consider splitting it by subsection"
            )
        chunks.append(fragment)

    chunks.append(skeleton[cursor:])
    html = "".join(chunks)

    if SECTION_RE.search(html):
        errors.append("Unresolved GUIDE:SECTION placeholder remains in output")

    if sections_dir.is_dir():
        orphans = sorted(
            p.name for p in sections_dir.glob("*.html") if p.is_file() and p.name not in used_files
        )
        for name in orphans:
            errors.append(
                f"Orphan section fragment not referenced by skeleton/meta: {name}"
            )

    return html


DEMOS_OBJECT_RE = re.compile(r"\b(?:const|let|var)\s+demos\s*=\s*\{")
KEY_AT_DEPTH1_RE = re.compile(r"\s*(?:([A-Za-z0-9_$-]+)|(['\"])([A-Za-z0-9_$-]+)\2)\s*:")


def extract_inline_demo_keys(html):
    """Return top-level keys of an inline `const demos = {...}` literal, or None if absent."""
    match = DEMOS_OBJECT_RE.search(html)
    if not match:
        return None
    keys = set()
    depth = 1
    i = match.end()
    expect_key = True
    n = len(html)
    while i < n and depth > 0:
        ch = html[i]
        nxt = html[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            end = html.find("\n", i + 2)
            i = n if end == -1 else end + 1
            continue
        if ch == "/" and nxt == "*":
            end = html.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            while i < n:
                if html[i] == "\\":
                    i += 2
                    continue
                if html[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if depth == 1 and expect_key:
            key_match = KEY_AT_DEPTH1_RE.match(html, i)
            if key_match:
                keys.add(key_match.group(1) or key_match.group(3))
                i = key_match.end()
                expect_key = False
                continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                break
        elif ch == "," and depth == 1:
            expect_key = True
        elif not ch.isspace():
            expect_key = False
        i += 1
    return keys


def validate_packet_spec(context, packet):
    problems = []
    if packet is False or packet is None or isinstance(packet, str):
        return problems
    items = packet if isinstance(packet, list) else [packet]
    if not items:
        return problems
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("on"), str) or not item["on"].strip():
            problems.append(
                f'{context}.packet must be false, a string, {{"on": "<actor-id>", "text": "..."}}, or a list of such objects'
            )
        elif "text" in item and not isinstance(item["text"], str):
            problems.append(f"{context}.packet.text must be a string")
    return problems


def validate_demo_steps(name, steps):
    problems = []
    for position, step in enumerate(steps, start=1):
        context = f"{name}: step {position}"
        if not isinstance(step, dict):
            problems.append(f"{context} must be an object")
            continue
        title = step.get("title")
        if not isinstance(title, str) or not title.strip():
            problems.append(f"{context} requires a nonempty title")
        if "states" in step and not isinstance(step["states"], dict):
            problems.append(f"{context}.states must be an object mapping actor ids to text")
        for field in ("active", "done"):
            if field in step and (
                not isinstance(step[field], list)
                or any(not isinstance(item, str) for item in step[field])
            ):
                problems.append(f"{context}.{field} must be a list of actor/connection ids")
        if "packet" in step:
            problems.extend(validate_packet_spec(context, step["packet"]))
        if "table" in step and (
            not isinstance(step["table"], list)
            or any(not isinstance(row, list) or len(row) != 2 for row in step["table"])
        ):
            problems.append(f"{context}.table must be a list of [key, value] pairs")
    return problems


def load_demos(html, demos_dir, errors, warnings):
    has_marker = bool(DEMO_MARKER_RE.search(html))
    demo_steps = {}
    if not has_marker:
        if demos_dir and demos_dir.is_dir() and any(demos_dir.iterdir()):
            errors.append("Demo fragments exist but skeleton has no /* GUIDE:DEMOS */ placeholder")
        inline_keys = extract_inline_demo_keys(html)
        return html, inline_keys, demo_steps

    inline_keys = extract_inline_demo_keys(html)
    demos = {}
    if demos_dir and demos_dir.is_dir():
        for path in sorted(demos_dir.iterdir()):
            if not path.is_file() or path.suffix not in (".json", ".js"):
                continue
            key = path.stem
            if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
                errors.append(f"Invalid demo key '{key}' in {path.name}")
                continue
            if inline_keys and key in inline_keys:
                errors.append(f"Demo key '{key}' in {path.name} conflicts with an existing inline demo")
                continue
            if key in demos:
                errors.append(f"Duplicate demo key '{key}' ({path.name} conflicts with earlier file)")
                continue
            raw = path.read_text(encoding="utf-8").strip()
            if path.suffix == ".json":
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    errors.append(f"{path.name}: invalid JSON: {exc}")
                    continue
                if isinstance(data, dict) and "steps" in data:
                    data = data["steps"]
                if not isinstance(data, list) or len(data) < 2:
                    errors.append(f"{path.name}: demo steps must be a JSON array with at least 2 steps")
                    continue
                step_errors = validate_demo_steps(path.name, data)
                if step_errors:
                    errors.extend(step_errors)
                    continue
                demos[key] = json.dumps(data, ensure_ascii=False, indent=6)
                demo_steps[key] = data
            else:
                if not raw:
                    errors.append(f"{path.name}: demo JS expression is empty")
                    continue
                demos[key] = raw

    if demos:
        indent = "      "
        entries = [f'{indent}"{key}": {value}' for key, value in demos.items()]
        replacement = ",\n".join(entries)
        html = DEMO_MARKER_RE.sub(lambda _: replacement, html, count=1)
    else:
        html = DEMO_MARKER_RE.sub("", html, count=1)

    if DEMO_MARKER_RE.search(html):
        errors.append("Unresolved GUIDE:DEMOS placeholder remains in output")

    if inline_keys is None:
        return html, None, demo_steps
    return html, inline_keys | set(demos), demo_steps


def validate_demo_dom_bindings(scanner, demo_steps, errors):
    for key, steps in demo_steps.items():
        dom_info = scanner.demos.get(key)
        if not dom_info:
            continue
        actors = dom_info["actors"]
        uis = dom_info["uis"]
        packet_actors = dom_info["packet_actors"]
        for idx, step in enumerate(steps, start=1):
            ctx = f'demo "{key}" step {idx}'
            for field in ("active", "done"):
                for actor_id in step.get(field) or []:
                    if actor_id not in actors:
                        errors.append(
                            f'{ctx}: {field} references "{actor_id}" which has no [data-actor="{actor_id}"] in canvas'
                        )
            for ui_id in (step.get("states") or {}).keys():
                if ui_id not in uis:
                    errors.append(
                        f'{ctx}: states key "{ui_id}" has no [data-ui="{ui_id}"] in canvas'
                    )
            pkt = step.get("packet")
            if isinstance(pkt, str) and not dom_info["has_packet"]:
                errors.append(f'{ctx}: packet text specified but canvas has no [data-ui="packet"]')
            elif isinstance(pkt, (dict, list)):
                items = pkt if isinstance(pkt, list) else [pkt]
                for item in items:
                    target = item.get("on")
                    if target not in actors:
                        errors.append(
                            f'{ctx}: packet.on "{target}" has no [data-actor="{target}"] in canvas'
                        )
                    elif target not in packet_actors:
                        errors.append(
                            f'{ctx}: packet.on "{target}" has no nested [data-ui="packet"] inside [data-actor="{target}"]'
                        )


def validate_html(html, demos, demo_steps, errors, warnings):
    scanner = GuideHTMLScanner()
    scanner.feed(html)
    scanner.close()

    seen = set()
    duplicates = set()
    for item in scanner.ids:
        if item in seen:
            duplicates.add(item)
        seen.add(item)
    for item in sorted(duplicates):
        errors.append(f"Duplicate element id: #{item}")

    for target in scanner.anchor_hrefs:
        if target not in seen:
            errors.append(f"Anchor link #{target} has no matching element id")

    used_demos = set(scanner.demos.keys())
    if demos is None:
        if used_demos or demo_steps:
            warnings.append("Could not locate `const demos = {...}`; skipped data-demo cross-check")
    else:
        for key in sorted(used_demos - set(demos)):
            errors.append(f'data-demo="{key}" has no matching entry in demos')
        for key in sorted(set(demos) - used_demos):
            warnings.append(f'Demo "{key}" is defined but not used by any data-demo element')

    validate_demo_dom_bindings(scanner, demo_steps, errors)

    html_no_code = CODE_BLOCK_RE.sub("", html)
    if EXTERNAL_RESOURCE_RE.search(html_no_code):
        errors.append("External network resource reference found; guide must be a single offline file")

    if scanner.has_sidebar:
        scroll_re = r"overflow(?:-y)?\s*:\s*(?:auto|scroll)"
        sidebar_scrolls = any(
            re.search(scroll_re, rule) for rule in re.findall(r"\.sidebar\s*\{([^}]*)\}", html)
        )
        nav_scrolls = any(
            re.search(scroll_re, rule) for rule in re.findall(r"\.sidebar\s+nav\s*\{([^}]*)\}", html)
        )
        if sidebar_scrolls and not nav_scrolls:
            warnings.append(
                "Sidebar scrolls as a whole so .reader-start scrolls away on long menus; "
                "set .sidebar overflow:hidden and .sidebar nav flex:1 1 auto; min-height:0; overflow-y:auto"
            )

    scripts = [m for m in SCRIPT_RE.finditer(html) if not SRC_ATTR_RE.search(m.group(1))]
    node = shutil.which("node")
    if scripts and node:
        for index, match in enumerate(scripts, start=1):
            code = match.group(2)
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tmp:
                tmp.write(code)
                tmp_path = Path(tmp.name)
            try:
                proc = subprocess.run(
                    [node, "--check", str(tmp_path)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout).strip().splitlines()
                    key_lines = [line.strip() for line in detail if "Error:" in line]
                    summary = key_lines[0] if key_lines else (detail[-1] if detail else f"exit code {proc.returncode}")
                    errors.append(f"Inline <script> #{index} JS syntax error: {summary}")
            except (OSError, subprocess.TimeoutExpired) as exc:
                warnings.append(f"Inline <script> #{index} syntax check skipped: {exc}")
            finally:
                tmp_path.unlink(missing_ok=True)
    elif scripts:
        warnings.append("node not found; inline <script> syntax check skipped")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--meta", type=Path, help="Guide metadata JSON (uses built-in template automatically)")
    src_group.add_argument("--skeleton", type=Path, help="Explicit HTML skeleton or standalone HTML file")
    parser.add_argument(
        "--template",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "assets" / "html-guide-template.html",
        help="Base HTML template for --meta mode",
    )
    parser.add_argument("--sections", type=Path, help="Directory containing <section-id>.html fragments")
    parser.add_argument("--demos", type=Path, help="Directory containing <demo-key>.json (or .js) fragments")
    parser.add_argument("--output", type=Path, help="Final single-file HTML output path")
    parser.add_argument("--check", action="store_true", help="Validate only without writing an output file")
    args = parser.parse_args()

    if not args.check and not args.output:
        parser.error("either --output or --check is required")

    errors = []
    warnings = []
    if args.meta:
        skeleton = build_skeleton_from_meta(args.meta, args.template, errors)
    else:
        try:
            skeleton = args.skeleton.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"Cannot read skeleton: {exc}", file=sys.stderr)
            return 1

    if not errors:
        html = load_sections(skeleton, args.sections, errors, warnings) if args.sections else skeleton
        if not args.sections and SECTION_RE.search(skeleton):
            errors.append("Skeleton/meta has GUIDE:SECTION placeholders but --sections was not provided")
        html, demos, demo_steps = load_demos(html, args.demos, errors, warnings)
        validate_html(html, demos, demo_steps, errors, warnings)
    else:
        html, demos = "", None

    for warning in warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if errors:
        for error in errors:
            print(f"Error: {error}", file=sys.stderr)
        print("Validation failed; output file was not written.", file=sys.stderr)
        return 1

    section_count = len(list(SECTION_RE.finditer(skeleton)))
    demo_count = str(len(demos)) if demos is not None else "inline"

    if args.check:
        size_kb = len(html.encode("utf-8")) / 1024
        label = args.meta or args.skeleton
        print(f"Validated {label} ({size_kb:.1f} KiB, {demo_count} demos, 0 errors, {len(warnings)} warnings)")
        return 0

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(html, encoding="utf-8")
    except OSError as exc:
        print(f"Cannot write output: {exc}", file=sys.stderr)
        return 1

    size_kb = args.output.stat().st_size / 1024
    print(
        f"Assembled {args.output} ({size_kb:.1f} KiB, {section_count} sections, "
        f"{demo_count} demos, 0 errors, {len(warnings)} warnings)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
