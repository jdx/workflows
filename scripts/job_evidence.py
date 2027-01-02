"""Required runner and step evidence from the reviewed workflows."""

MAC_BUILD = "maintainer / build (macos-latest)"
WIN_BUILD = "maintainer / build-windows"
WIN = "maintainer / ci-windows"
MAC1 = "maintainer / ci-hosted-bats (macos-latest, shard 1/2)"
MAC2 = "maintainer / ci-hosted-bats (macos-latest, shard 2/2)"
MAC_RUNNER = "namespace-profile-endev-macos-arm64;overrides.cache-tag=hk-macos"
LIB = "mise run test:bats:libgit2"
NOGIT = "mise run test:bats:nogit"
LINUX_ONLY = {
    "Identify the runner's Python for the Bats tool cache key",
    "Restore Bats mise tools",
    "Save Bats mise tools",
}
CHECKOUT = "Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
UPLOAD = "Run actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
DOWNLOAD = "Run actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"
WINDOWS_TESTS = ("Run cargo tests", "Run Pester e2e tests")
# Required steps in execution order and the only allowed intentional skips.
CONTRACT = {
    MAC_BUILD: (MAC_RUNNER, ("Run mise run build", UPLOAD), set()),
    WIN_BUILD: ("windows-latest", ("Build", UPLOAD), set()),
    MAC1: ("macos-latest", (DOWNLOAD, LIB, NOGIT), LINUX_ONLY),
    MAC2: ("macos-latest", (DOWNLOAD, LIB), LINUX_ONLY | {NOGIT}),
    WIN: (
        "windows-latest",
        (DOWNLOAD, "Generate builtins metadata", *WINDOWS_TESTS),
        set(),
    ),
}


FNOX = {
    "maintainer / msrv": (
        "namespace-profile-endev-linux-amd64;overrides.cache-tag=cache",
        ("Install system dependencies", "Run cargo msrv verify"),
        set(),
    ),
    "maintainer / no-default-features": (
        "namespace-profile-endev-linux-amd64;overrides.cache-tag=fnox-linux",
        (
            "Install Rust components",
            "Run clippy without default features",
            "Run tests without default features",
            "Check the binary does not link libudev",
        ),
        set(),
    ),
}


def signature(run, name, job, checkout):
    if name in FNOX:
        runner, required, skipped = FNOX[name]
        checkout_step = "Check out fnox"
    else:
        runner, required, skipped = CONTRACT[name]
        checkout_step = CHECKOUT
    if not (
        job["run_id"] == run["id"]
        and job["run_attempt"] == 1
        and job["head_sha"] == run["head_sha"]
        and job["labels"] == [runner]
        and job["conclusion"] == "success"
    ):
        raise ValueError("platform job provenance")
    marker = f"Verify platform checkout {checkout}"
    steps = job["steps"]
    names = [step["name"] for step in steps]
    if len(names) != len(set(names)) or not skipped.issubset(names):
        raise ValueError("platform steps")
    for step in steps:
        expected = "skipped" if step["name"] in skipped else "success"
        if step["status"] != "completed" or step["conclusion"] != expected:
            raise ValueError("platform step result")
    positions = [names.index(label) for label in (checkout_step, marker, *required)]
    if positions != sorted(positions):
        raise ValueError("platform step order")
    names[positions[1]] = "Verify platform checkout"
    return names
