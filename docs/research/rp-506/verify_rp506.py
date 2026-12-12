"""Review-only replay. Run from a clean RP-506 repository with a pinned Python."""
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

HEAD = "a1c460cbe4c94de7db45e84efb4fd5f3fc995b40"
SOLVER = "backend/app/solver/branch_and_bound.py"
DIFF = "backend/tests/test_solver_differential.py"
EXPAND = "backend/tests/test_remitbench_expand.py::test_expansion_of_the_examples_is_pinned_and_repeatable"
GENERATED = "test_solver_enumerator_brute_force_and_cpsat_agree_on_generated_ledgers"
LARGE = "test_solver_and_cpsat_agree_on_60_ledgers_beyond_the_enumerators_limits"
FAMILY = "test_adversarial_family_all_four_searches_agree"
EXPECT = {GENERATED: None, LARGE: "assert _verdict(len(limited.solutions)) == reference"}
for name in ("equal_amounts", "credits_equal_to_differences", "sum_of_others", "one_minor_unit_apart"):
    EXPECT[FAMILY + "[" + name + "]"] = (None if name == "credits_equal_to_differences"
                                        else "assert _solver_keys(bundle) == expected")


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def clean():
    def git(*args):
        return subprocess.check_output(["git", *args]).strip()
    require(git("rev-parse", "HEAD").decode() == HEAD, "Expected exact RP-506 commit")
    require(not git("status", "--short"), "Use a clean checkout with this script outside it")
    require(not git("rev-parse", "--show-prefix"), "Start at the repository root")


def copy_sources(dest):
    # Only tracked Python, pytest configuration and the public example fixtures.
    paths = subprocess.check_output(["git", "ls-files", "-z", "backend/app", "backend/tests",
                                    "backend/scripts", "backend/remitbench", "backend/pytest.ini",
                                    "bench/examples"]).decode().split("\0")
    for name in paths:
        if not name or not (name.endswith(".py") or name == "backend/pytest.ini"
                            or name.startswith("bench/examples/") and name.endswith(".json")):
            continue
        file = Path(name)
        require(file.is_file() and not file.is_symlink(), "Missing or unexpected source " + name)
        (dest / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, dest / file)


def inject(dest):
    for file, digest in [(SOLVER, "4d3eb682bd856d804cf5761b9e40aacea86332a18a43b33836d85f7e4aadb1f4"),
                         (DIFF, "be88fff2fbe389cf21b3482ab714ec0598a0210ddac59adcb768e1ec92ccecd8")]:
        require(hashlib.sha256((dest / file).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest,
                "Source mismatch " + file)
    path = dest / SOLVER
    text = path.read_text(encoding="utf-8")
    for before, after in [("if net > self.target:", "if net > self.target + 1:"),
                          ("if net + reach[index] < self.target:", "if net + reach[index] < self.target - 1:")]:
        require(text.count(before) == 1, "Missing or duplicated mutation anchor")
        text = text.replace(before, after)
    path.write_bytes(text.encode("utf-8"))


def assess(xml, code, stage):
    tests = ET.parse(xml).findall(".//testcase")
    require(all(t.find("error") is None and t.find("skipped") is None for t in tests),
            "Error or skip during " + stage)
    if stage != "mutation":
        require(code == 0 and len(tests) == (14 if stage == "baseline" else 1)
                and all(t.find("failure") is None for t in tests), "Unexpected " + stage)
        return
    require(code == 1 and len(tests) == len(EXPECT)
            and {t.attrib["name"] for t in tests} == set(EXPECT), "Unexpected mutation selection")
    for test in tests:
        key = test.attrib["name"]
        failure = test.find("failure")
        marker = EXPECT[key]
        if marker is None:
            require(failure is None, "Unexpected failure in " + key)
        else:
            require(failure is not None and marker in (failure.text or ""), "Check failure site for " + key)
        print(key, "caught" if marker else "passed")


def run(dest, stage, selection):
    xml = dest / (stage + ".xml")
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTEST_ADDOPTS", "PYTEST_PLUGINS", "HYPOTHESIS_PROFILE"):
        env.pop(key, None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               HYPOTHESIS_STORAGE_DIRECTORY=str(dest / "hypothesis"))
    args = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "--tb=long", "--junitxml=" + str(xml), *selection]
    code = subprocess.run(args, cwd=dest, env=env).returncode
    require(xml.exists(), "Missing pytest report")
    assess(xml, code, stage)


def main():
    require(sys.version_info[:2] in [(3, 9), (3, 13)], "Use installed Python 3.9 or 3.13")
    clean()
    print(HEAD, platform.python_version(), flush=True)
    for pkg, expected in [("pytest", "8.3.5"), ("ortools", "9.15.6755"), ("hypothesis", "6.141.1")]:
        require(importlib.metadata.version(pkg) == expected, "Version mismatch for " + pkg)
    with TemporaryDirectory(prefix="rp506-review-") as work:
        dest = Path(work)
        copy_sources(dest)
        run(dest, "baseline", [DIFF])
        run(dest, "expansion", [EXPAND])
        inject(dest)
        run(dest, "mutation", [DIFF + "::" + name for name in (GENERATED, LARGE, FAMILY)])
    clean()
    print("Review replay matched RP-506 section 10 on", platform.python_version())


if __name__ == "__main__":
    main()
