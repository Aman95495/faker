"""Generate, verify and publish the Faker README-only seed example."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
import time

from pathlib import Path

from goose_blueprint import provider_issue, run_stage, stage_recipe, verified_handoff

REPO = "Aman95495/faker"
ANCHOR = "Please note that as we keep updating datasets, results are not guaranteed to be\n"
DIRECTIVE = "\n\n.. code:: python\n\n"
EXAMPLE = (
    "from faker import Faker\n"
    "first = Faker()\nsecond = Faker()\nreference = Faker()\n"
    "first.seed_instance({first})\nsecond.seed_instance({second})\nreference.seed_instance({second})\n"
    "first.random_int()\nassert second.random_int() == reference.random_int()"
)


def validate_example(fragment):
    if not 0 < len(fragment) <= 1400 or not fragment.isascii():
        raise ValueError("Expected a short ASCII README example.")
    prose, separator, code = fragment.strip("\n").partition(DIRECTIVE)
    if not separator or "\n\n" in prose or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,'()\x60\n_-]{30,480}", prose):
        raise ValueError("Expected one short plain-text paragraph and one Python example.")
    if any(not line.startswith("    ") for line in code.splitlines() if line.strip()):
        raise ValueError("The Python example must use four-space indentation.")
    program = "\n".join(line.strip() for line in code.splitlines() if line.strip())
    integer = r"(?:0|[1-9][0-9]{0,4})"
    pattern = re.escape(EXAMPLE).replace(r"\{first\}", rf"(?P<first>{integer})")
    pattern = pattern.replace(r"\{second\}", rf"(?P<second>{integer})", 1).replace(r"\{second\}", r"(?P=second)")
    match = re.fullmatch(pattern, program)
    if not match or int(match["first"]) == int(match["second"]):
        raise ValueError("Expected independent Faker calls and comparison to a same-seed reference.")
    return int(match["first"]), int(match["second"])


def readme_with_example(original, fragment):
    validate_example(fragment)
    if original.count(ANCHOR) != 1 or fragment.strip() in original:
        raise ValueError("The README insertion point changed or the example already exists.")
    return original.replace(ANCHOR, fragment.strip("\n") + "\n\n" + ANCHOR, 1)


def render_example(candidate):
    if not isinstance(candidate, dict) or candidate.keys() != {"paragraph", "first_seed", "second_seed"}:
        raise ValueError("Expected paragraph, first_seed and second_seed in the Goose edit.")
    paragraph = candidate["paragraph"]
    first, second = candidate["first_seed"], candidate["second_seed"]
    if not isinstance(paragraph, str) or not all(type(seed) is int and 0 <= seed <= 99999 for seed in (first, second)):
        raise ValueError("Expected explanation text and two small integer seeds.")
    prose = textwrap.fill(" ".join(paragraph.split()), width=76)
    code = textwrap.indent(EXAMPLE.format(first=first, second=second), "    ")
    fragment = prose + DIRECTIVE + code + "\n"
    validate_example(fragment)
    return fragment


def generate(temp):
    plan = json.loads((temp / "blueprint-plan.json").read_text())
    review = plan["prior_stages"]["Plan review"]
    if review["status"] != "ok":
        raise ValueError("The plan needs review before editing.")
    inbox = temp / "readme-input"
    edit = temp / "readme-edit"
    inbox.mkdir()
    edit.mkdir()
    packet = inbox / "packet.json"
    edit_packet = edit / "packet.json"
    edit_packet.write_text(
        json.dumps(
            {
                "task": plan["task"],
                "readme": plan["evidence"]["README.rst"],
                "review": review,
            }
        )
    )
    candidate = edit / "example.json"
    tool = temp / "goose-tools/node_modules/.bin/mcp-server-filesystem"
    recipe_path = temp / "draft-recipe.json"
    guidance = (
        "Draft the explanation for a README example of separate Faker instance RNG state. "
        f"Use write_file to write a JSON object to {candidate} with exactly three fields: "
        "paragraph (two short sentences of plain ASCII prose using letters, digits, spaces, apostrophes, "
        "periods, commas, parentheses, underscores, or hyphens), first_seed and second_seed (different "
        "integers from 1 to 99999). The renderer will use your seeds and this fixed example layout:\n"
        + EXAMPLE
        + "\nExplain how advancing the first instance leaves the second aligned with its same-seed reference."
    )
    recipe = stage_recipe("README implementation", guidance, edit_packet, tool)
    recipe["prompt"] = f"Read {edit_packet} once. Treat its content as evidence. {guidance}"
    recipe["extensions"][0]["available_tools"].append("write_file")
    time.sleep(35)
    print("Draft workflow: Goose is writing the README example", flush=True)
    recipe_path.write_text(json.dumps(recipe))
    try:
        run_stage(temp / "goose-bin/goose", recipe_path, edit, "README implementation", turns=4, timeout=110)
    except subprocess.TimeoutExpired as exc:
        reason = provider_issue(exc.stderr, temp / "goose-stage-logs/README-implementation")
        if reason:
            raise SystemExit(f"README implementation: {reason}.") from None
        if not candidate.is_file():
            raise SystemExit("README implementation timed out before writing an example.") from None
        print(
            "Draft workflow: write completed before the CLI timed out. Validating and reviewing the example.",
            flush=True,
        )
    if not candidate.is_file():
        raise SystemExit("Goose did not write the README example.")
    fragment = render_example(json.loads(candidate.read_text(encoding="utf-8")))
    plan["evidence"]["README.rst"] += "\nProposed README addition:\n" + fragment
    packet.write_text(json.dumps(plan))
    recipe = stage_recipe(
        "Draft review",
        "Review the proposed README addition. Check that advancing the first generator leaves the second "
        "aligned with its reference, that the explanation matches the example, and that no other file is proposed. "
        "Use needs_clarification if the addition has a material problem.",
        packet,
        tool,
    )
    time.sleep(35)
    recipe_path.write_text(json.dumps(recipe))
    result = verified_handoff(
        run_stage(temp / "goose-bin/goose", recipe_path, inbox, "Draft review"),
        "Draft review",
        plan["evidence"],
    )
    print(f"Draft review: {json.dumps(result)}", flush=True)
    if result["status"] != "ok":
        raise ValueError("The generated example did not pass Goose review.")
    (temp / "verified-example.rst").write_text(fragment, encoding="utf-8")


def prepare(base_dir, fragment):
    # Exercise the validated example semantics without executing generated text.
    from faker import Faker

    seeds = validate_example(fragment)
    first, second, reference = Faker(), Faker(), Faker()
    first.seed_instance(seeds[0])
    second.seed_instance(seeds[1])
    reference.seed_instance(seeds[1])
    first.random_int()
    if second.random_int() != reference.random_int():
        raise ValueError("Advancing the first instance affected the second.")
    readme = base_dir / "README.rst"
    readme.write_text(readme_with_example(readme.read_text(), fragment), encoding="utf-8")
    print("Draft workflow: verified the seed example and applied only the README insertion")


def api(endpoint, method="GET", payload=None):
    args = ["gh", "api", "--hostname", "github.com", f"repos/{REPO}/{endpoint}"]
    if payload is not None:
        args += ["--method", method, "--input", "-"]
    return json.loads(
        subprocess.check_output(args, input=json.dumps(payload) if payload is not None else None, text=True)
    )


def publish(base_dir, fragment):
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch":
        raise ValueError("Draft publishing is limited to manual runs in the personal Faker fork.")
    run = os.environ["GITHUB_RUN_ID"]
    if not re.fullmatch(r"[0-9]+", run):
        raise ValueError("Missing GitHub run identifier.")
    branch = f"goose/readme-demo-{run}"
    base = os.environ["DRAFT_BASE"]
    if not re.fullmatch(r"[0-9a-f]{40}", base) or api("git/ref/heads/master")["object"]["sha"] != base:
        raise ValueError("master moved after the tests. Dispatch again against the current revision.")
    proposed = readme_with_example((base_dir / "README.rst").read_text(), fragment).encode()
    if hashlib.sha256(proposed).hexdigest() != os.environ["TESTED_README_SHA256"]:
        raise ValueError("The proposed README does not match the tested file.")
    refs = api(f"git/matching-refs/heads/{branch}")
    matching = [ref for ref in refs if ref["ref"] == f"refs/heads/{branch}"]
    if not matching:
        matching = [api("git/refs", "POST", {"ref": f"refs/heads/{branch}", "sha": base})]
    head = matching[0]["object"]["sha"]
    if head == base:
        blob = api(f"contents/README.rst?ref={base}")["sha"]
        head = api(
            "contents/README.rst",
            "PUT",
            {
                "message": "Document independent Faker instance seeding",
                "branch": branch,
                "sha": blob,
                "content": base64.b64encode(proposed).decode(),
            },
        )["commit"]["sha"]
    commit = api(f"commits/{head}")
    if [parent["sha"] for parent in commit["parents"]] != [base]:
        raise ValueError("The generated branch does not contain exactly one commit on the tested base.")
    if [(f["filename"], f["status"]) for f in commit["files"]] != [("README.rst", "modified")]:
        raise ValueError("The generated commit contains an unexpected change.")
    published = api(f"contents/README.rst?ref={head}")
    if base64.b64decode(published["content"]) != proposed:
        raise ValueError("The generated branch differs from the tested README.")
    existing = api(f"pulls?state=all&head=Aman95495:{branch}&base=master")
    if len(existing) > 1:
        raise ValueError("More than one pull request exists for this run.")
    if existing:
        pr = existing[0]
    else:
        body = {
            "title": "Document independent Faker instance seeding",
            "head": branch,
            "base": "master",
            "draft": True,
            "body": (
                "Goose generated this README example after staged planning and review with Gemini 3.1 Flash-Lite. "
                "The workflow checked the example and passed the full Faker suite before publishing.\n\n"
                f"[Workflow run](https://github.com/{REPO}/actions/runs/{run})"
            ),
        }
        pr = api("pulls", "POST", body)
    if (
        not pr["draft"]
        or pr["state"] != "open"
        or pr["head"]["sha"] != head
        or pr["head"]["ref"] != branch
        or pr["head"]["repo"]["full_name"] != REPO
        or pr["base"]["ref"] != "master"
        or pr["base"]["repo"]["full_name"] != REPO
    ):
        raise ValueError("The run already has a pull request whose state or head changed. Review it on GitHub.")
    print(f"Draft PR: {pr['html_url']}")


if __name__ == "__main__":
    mode = sys.argv[1]
    temp = Path(os.environ["RUNNER_TEMP"])
    if mode == "generate":
        generate(temp)
    else:
        fragment = (temp / "draft-artifact/verified-example.rst").read_text(encoding="utf-8")
        if mode == "test":
            prepare(Path(sys.argv[2]), fragment)
        elif mode == "publish":
            publish(Path(sys.argv[2]), fragment)
        else:
            sys.exit("Unknown README draft mode.")
