"""Translate the seven-language verified release. All network reads are public and pinned."""
import hashlib
import json
import math
import random
import re
import shutil
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "task-template"
DATA_REV = "56ff018c04a38e27ada1e9d0a6d5839a51f88f0d"
DATA_URL = f"https://huggingface.co/datasets/ByteDance-Seed/Multi-SWE-bench/resolve/{DATA_REV}"
RELEASE = json.loads((ROOT / "release.json").read_text())
PROMPTS = json.loads((ROOT / "prompts.json").read_text())
SEED = 1215
# The scope ledger retains these records. This build does not distribute runnable
# vulnerability reproductions, including those embedded by an issue author.
WITHHELD = {"facebook__zstd-1008", "fasterxml__jackson-databind-3621", "jqlang__jq-2839"}


def slug_for(instance):
    return re.sub("[^a-z0-9]+", "-", instance.lower()).strip("-")


def download(name, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            with urllib.request.urlopen(f"{DATA_URL}/{name}?download=true", timeout=120) as source, temp.open("wb") as out:
                shutil.copyfileobj(source, out)
            with temp.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Incomplete download of {name}")
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Release checksum mismatch for {target}")


def records(data_dir):
    for name, checksum in sorted(RELEASE["files"].items()):
        path = data_dir / name
        download(name, path, checksum)
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        record = json.loads(line)
                    except ValueError as exc:
                        raise ValueError(f"Invalid JSON in {path}, line {line_number}: {exc}") from exc
                    yield name.split("/")[0], record


def image_for(row):
    return f"mswebench/{row['org']}_m_{row['repo']}:pr-{row['number']}".lower()


def sampling_stratum(language, row):
    # The published zstd log parser has three different branches by PR number.
    branch = "default"
    if row["org"] == "facebook" and row["repo"] == "zstd":
        if 1831 <= row["number"] <= 2703:
            branch = "1831-2703"
        elif 1230 <= row["number"] <= 1748:
            branch = "1230-1748"
    return language, row["org"], row["repo"], branch


def select_sample(groups, count):
    """Allocate by largest deficit with a floor of one per repository."""
    total = sum(map(len, groups.values()))
    targets = {group: count * len(ids) / total for group, ids in groups.items()}
    allocated = dict.fromkeys(groups, 1)
    while sum(allocated.values()) < count:
        eligible = [g for g in groups if allocated[g] < len(groups[g])]
        group = max(sorted(eligible), key=lambda g: targets[g] - allocated[g])
        allocated[group] += 1
    rng = random.Random(SEED)
    selected = set()
    for group in sorted(groups):
        selected.update(rng.sample(sorted(groups[group]), allocated[group]))
    return selected


class MultiSweBenchAutoadapterAdapter:
    def __init__(self, output_dir, data_dir, split="full", language=None, task_ids=(), limit=None, overwrite=False):
        self.output_dir = Path(output_dir)
        self.data_dir = Path(data_dir)
        self.split = split
        self.language = language
        self.task_ids = set(task_ids)
        self.limit = limit
        self.overwrite = overwrite

    def run(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        groups = defaultdict(list)
        seen = set()
        for language, row in records(self.data_dir):
            item = row["instance_id"]
            slug = slug_for(item)
            if slug in seen or image_for(row) not in RELEASE["images"]:
                raise ValueError(f"Duplicate or unpublished task {item}")
            seen.add(slug)
            if item not in WITHHELD:
                groups[sampling_stratum(language, row)].append(slug)
        if len(seen) != len(RELEASE["images"]):
            raise ValueError("Verified image and data inventories disagree")
        selected = set().union(*map(set, groups.values()))
        if self.split == "parity":
            n = math.ceil(166 / (1 + 165 / len(seen)))
            selected = select_sample(groups, n)
        if self.language:
            selected &= {i for g, ids in groups.items() if g[0] == self.language for i in ids}
        if self.task_ids:
            requested = {slug_for(i) for i in self.task_ids}
            unknown = requested - selected
            if unknown:
                raise ValueError(f"Outside selected runnable set: {sorted(unknown)}")
            selected &= requested
        if self.limit is not None:
            selected = set(sorted(selected)[:self.limit])
        for language, row in records(self.data_dir):
            slug = slug_for(row["instance_id"])
            if slug not in selected:
                continue
            dest = self.output_dir / slug
            if dest.exists() and not self.overwrite:
                raise FileExistsError(f"{dest} already exists (use --overwrite)")
            with tempfile.TemporaryDirectory(prefix=".generate-", dir=self.output_dir) as tmp:
                task = Path(tmp) / slug
                self.render(task, language, row)
                previous = Path(tmp) / ".previous"
                if dest.exists():
                    if not self.overwrite:
                        raise FileExistsError(f"{dest} already exists (use --overwrite)")
                    dest.rename(previous)
                try:
                    task.rename(dest)
                except OSError:
                    if previous.exists() and not dest.exists():
                        previous.rename(dest)
                    raise
        return len(selected)

    @staticmethod
    def render(task, lang, row):
        name = row["instance_id"]
        repo = row["repo"]
        org = row["org"]
        workdir = f"{org}__{repo}__0.1"
        image = image_for(row)
        base = row["base"]["sha"]
        if not all(re.fullmatch(r"[a-zA-Z0-9_.-]+", s) for s in (repo, org)) or not re.fullmatch("[0-9a-f]{40}", base):
            raise ValueError(f"Unexpected release identifier in {name}")
        issue = row["resolved_issues"][0]
        prompt = PROMPTS[{"js": "javascript", "ts": "typescript"}.get(lang, lang)].format(
            workdir=workdir, base=base, issue=issue["title"] + "\n" + (issue["body"] or "")
        )
        context = dict(org=org, repo=repo, slug=slug_for(name), lang=lang, instance=name, base=base,
                       workdir=workdir, prompt=prompt, image=image.split(":")[0] + "@" + RELEASE["images"][image])
        # Maven and its test JVM can outgrow the sandbox before the default GC threshold.
        jvm_options = {
            ("fasterxml", "jackson-core"): "-Xmx4g",
            ("alibaba", "fastjson2"): "-Xmx3g -XX:ActiveProcessorCount=4",
        }.get((org, repo))
        context["runner_environment"] = (
            f'    environment:\n      _JAVA_OPTIONS: "{jvm_options}"\n' if jvm_options else ""
        )
        if (org, repo) == ("zeromicro", "go-zero"):
            context["runner_environment"] = '    environment:\n      GOMAXPROCS: "2"\n      GOFLAGS: "-p=1"\n'
        if name == "cli__cli-9868":
            # The dated compiler cache can lose a package archive during linking.
            # Recompile against the same toolchain and image-bundled modules.
            context["runner_environment"] = '    environment:\n      GOCACHE: /tmp/mswe-go-build\n'
        if (org, repo) == ("grpc", "grpc-go") and row["number"] in (3351, 3476):
            # The 40 ms DNS resolver test shares the sandbox with go test's other
            # packages. Go 1.24 defaults both pools to the visible machine size.
            context["runner_environment"] = '    environment:\n      GOMAXPROCS: "4"\n'
        if (org, repo) == ("tokio-rs", "tracing"):
            # Cargo and rustdoc have separate pools. Concurrent workspace
            # builds and doctest links can each exhaust the verifier's 8 GiB.
            context["runner_environment"] = '    environment:\n      CARGO_BUILD_JOBS: "2"\n      RUST_TEST_THREADS: "2"\n'
        if (org, repo) == ("sharkdp", "fd"):
            # Each integration test starts a separately multithreaded fd process.
            # Limit the outer Rust test pool. Keep the commands' own flags intact.
            context["runner_environment"] = '    environment:\n      RUST_TEST_THREADS: "2"\n'
        if name == "mui__material-ui-25815":
            # The native icon-builder fixtures write temporary SVG trees under
            # Mocha's two-second deadline. Use a private in-memory temp directory.
            context["runner_environment"] = (
                "    environment:\n      TMPDIR: /run/mswe-tmp\n"
                "    tmpfs:\n      - /run/mswe-tmp:rw,exec,mode=1777,size=512m\n"
            )
        if (org, repo) == ("elastic", "logstash") and row["number"] in (16968, 17020, 17021):
            # JRuby sizes pipeline workers from Java's detected CPU count. Apply
            # the four-CPU allocation inside DinD while inheriting the image's JVM options.
            context["runner_environment"] = "    cpus: 4.0\n"
        if name == "apache__dubbo-7041":
            # On JDK 17 this fixture partially updates the process environment
            # unless it can also access java.util, as in the revision's JDK 8/11 CI.
            context["runner_environment"] = (
                '    environment:\n      JAVA_TOOL_OPTIONS: "--add-opens=java.base/java.util=ALL-UNNAMED"\n'
            )
        if name == "mockito__mockito-3220":
            # This build lost its daemon. Keep the native concurrency on revisions
            # whose fail-fast test schedule determines which Gradle tasks run.
            context["runner_environment"] = (
                '    environment:\n      GRADLE_OPTS: "-Dorg.gradle.workers.max=2"\n'
            )
        if (org, repo) == ("ponylang", "ponyc") and row["number"] >= 4132:
            # These release Makefiles size program-test parallelism with nproc --all.
            context["runner_environment"] = '    environment:\n      MAKEFLAGS: "num_cores=4"\n'
        builds_vendored_llvm = (org, repo) == ("ponylang", "ponyc") and row["number"] in (3293, 3442)
        if builds_vendored_llvm:
            # These two native Makefiles build LLVM from source before compiling Ponyc.
            context["runner_environment"] = '    environment:\n      MAKEFLAGS: "-j4"\n'
        context["suite_command"] = "bash /home/fix-run.sh"
        if (org, repo) == ("iamkun", "dayjs"):
            # Every released script appends the external Codecov publisher to npm test.
            # Keep the script and the npm exit status, with a local post-test notice.
            worker_setup = ""
            if row["number"] in (
                1160, 1201, 1202, 1209, 1295, 1307, 1319, 1321, 1414, 1470, 1502, 1567,
                1611, 1725, 1953, 1954, 1964, 2175, 2231, 2367, 2369, 2377, 2399, 2420, 2532,
            ):
                # These revisions share one unmocked 100 ms locale-test margin and
                # the same Jest 22 CLI. Its default pool sees 31 workers on four CPUs.
                worker_setup = (
                    'npm() { if [[ "$$#" == 3 && "$$1" == test && "$$2" == -- && "$$3" == --verbose ]]; '
                    'then command npm "$$@" --maxWorkers=4; else command npm "$$@"; fi; }; export -f npm; '
                )
            context["suite_command"] = (
                "bash -c 'codecov() { echo External coverage reporting disabled.; }; "
                + worker_setup + "export -f codecov; exec bash /home/fix-run.sh'"
            )
        is_vue = (org, repo) == ("vuejs", "core")
        legacy_vitest = is_vue and row["number"] in (8365, 8381, 8402, 8535, 8538, 8911, 9442)
        if legacy_vitest:
            # Vitest 0.30.1 and 0.34.4 use os.cpus(), even with a CPU affinity.
            # Three suite workers leave one CPU for the parent on this allocation.
            context["runner_environment"] = (
                '    environment:\n      VITEST_MIN_THREADS: "3"\n      VITEST_MAX_THREADS: "3"\n'
            )
        # These 105 pinned Svelte revisions run Vitest 2.0.5 with the same
        # default worker pool and the same two deadline-sensitive SSR samples.
        # PR 13026 is on the older Vitest 1.6.0 branch.
        bounded_svelte = (
            (org, repo) == ("sveltejs", "svelte") and row["number"] >= 13018 and row["number"] != 13026
        )
        if (org.lower(), repo) == ("kong", "insomnia") or (is_vue and not legacy_vitest) or bounded_svelte:
            # Jest and Vitest size their pools from the process CPU affinity.
            # A container quota alone can leave all host CPUs visible to Node.
            context["suite_command"] = (
                "python3 -c 'import os; os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:4]); "
                'os.execl("/bin/bash", "bash", "/home/fix-run.sh")\''
            )
        # Leave room for both packed and extracted layers and the repository's test build.
        max_bytes = RELEASE["max_compressed_bytes"][image.split(":")[0]]
        disk_gib = 12 if max_bytes < 1_000_000_000 else 20 if max_bytes < 2_200_000_000 else 30
        context["verifier_timeout"] = 10800 if builds_vendored_llvm else 3600
        context["verifier_disk_mb"] = (20 if builds_vendored_llvm else disk_gib) * 1024
        shutil.copytree(TEMPLATE, task)
        # Wheels and working trees can install package data with different modes.
        for script in (task / "solution/solve.sh", task / "tests/test.sh"):
            script.chmod(0o755)
        for rel in ("task.toml", "environment/Dockerfile", "tests/docker-compose.yaml", "solution/solve.sh"):
            file = task / rel
            content = file.read_text().format(**context)
            if rel == "task.toml":
                content = content.replace("storage_mb = 30720", f"storage_mb = {disk_gib * 1024}")
            if rel == "task.toml" and (jvm_options or (org, repo) == ("elastic", "logstash")):
                section = "[verifier.environment]\ncpus = 4\nmemory_mb = "
                content = content.replace(section + "8192", section + "12288")
            file.write_text(content)
        if (org, repo) == ("iamkun", "dayjs"):
            # Both services communicate over this bridge. Day.js needs no external
            # network during grading and image pulls happen before the bridge starts.
            with (task / "tests/docker-compose.yaml").open("a", encoding="utf-8") as out:
                out.write("networks:\n  default:\n    internal: true\n")
        files = None
        if (org, repo) == ("elastic", "logstash"):
            files = ROOT / "logstash"
            init_script = task / "tests/release-lock.gradle"
            shutil.copy(files / init_script.name, init_script)
            if name == "elastic__logstash-15233":
                # This 8.10.0 source image lacks the distribution's dependency lock.
                with init_script.open("a", encoding="utf-8") as out:
                    out.write("\n" + (files / "i18n-8.10.0.gradle").read_text())
        elif (org, repo) == ("sharkdp", "bat") and row["number"] in (1402, 1518):
            # Both commits' own CI pins Rust 1.42.0. Rust 1.85 aborts their
            # integration binary before all expected test cases can run.
            files = ROOT / "bat"
        elif builds_vendored_llvm:
            files = ROOT / "ponyc"
        elif (org, repo) == ("simdjson", "simdjson") and row["number"] in (949, 954, 958):
            files = ROOT / "simdjson"
        runner_definition = None
        if files is not None:
            runner_definition = (files / "Runner.Dockerfile").read_text().format(**context)
        elif name == "sveltejs__svelte-9784":
            # The image preparation tolerated a failed install. Finish the author's
            # locked workspace setup so the offline agent and the verifier have Vitest.
            setup = (
                "RUN cd /home/svelte && pnpm install --frozen-lockfile "
                "&& test -x node_modules/.bin/vitest && git diff --exit-code -- pnpm-lock.yaml\n"
            )
            with (task / "environment/Dockerfile").open("a", encoding="utf-8") as out:
                out.write(setup)
            runner_definition = f"FROM {context['image']}\n{setup}"
        if runner_definition is not None:
            (task / "tests/Runner.Dockerfile").write_text(runner_definition)
            compose = task / "tests/docker-compose.yaml"
            compose.write_text(compose.read_text().replace(
                f"    image: {context['image']}\n",
                "    build:\n      context: .\n      dockerfile: Runner.Dockerfile\n",
            ))
        (task / "instruction.md").write_text(prompt)
        (task / "solution/fix.patch").write_bytes(row["fix_patch"].encode())
        tests = task / "tests"
        (tests / "test.patch").write_bytes(row["test_patch"].encode())
        ref = {k: row[k] for k in ("org", "repo", "number", "run_result", "test_patch_result")}
        for k in ("p2p_tests", "f2p_tests", "s2p_tests", "n2p_tests"):
            ref[k] = list(row[k])
        (tests / "reference.json").write_text(json.dumps(ref, separators=(",", ":")))
        shutil.copy(ROOT / "upstream/scorer.zip", tests)
        shutil.copy(ROOT / "upstream" / (image.split("/")[1].split(":")[0] + ".py"), tests / "repository.py")
