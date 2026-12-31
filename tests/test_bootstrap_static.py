"""Source checks and an isolated K3s cleanup fixture; no installer is run."""

import os
import re
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
K3S = "scripts/bootstrap/install-k3s.sh"
KUBECONFORM = "scripts/install/install-kubeconform.sh"
APPROVED_CLEANUP = r"""cleanup_installer() {
  local status=$?
  if ! sudo rm -f -- "$install_script"; then
    printf '[WARN] Failed to remove K3s staging path: %s\n' "$install_script" >&2 || :
  fi
  if ! sudo rmdir -- "$root_tmp"; then
    printf '[WARN] Failed to remove K3s staging path: %s\n' "$root_tmp" >&2 || :
  fi
  exit "$status"
}
trap cleanup_installer EXIT"""


def source(path):
    return (ROOT / path).read_bytes().decode("utf-8")


class BootstrapSourceTests(unittest.TestCase):
    def assert_in_order(self, text, *markers):
        for marker in markers:
            _, found, text = text.partition(marker)
            self.assertTrue(found, f"Missing or out of order: {marker}")

    def test_k3s_verifies_private_root_copy_before_execution(self):
        self.assert_in_order(
            source(K3S),
            "root_tmp=$(sudo mktemp -d ",
            'install_script="$root_tmp/install-k3s.sh"',
            "trap cleanup_installer EXIT",
            'sudo install -m 0700 -- "$repo_root/$K3S_INSTALL_SCRIPT_PATH" "$install_script"',
            "if ! printf",
            '"$install_script" |',
            "sudo sha256sum --check --status; then",
            "Pinned K3s installer checksum mismatch in root-owned staging.",
            '\n  exit 1\nfi\n',
            'sudo env INSTALL_K3S_VERSION="$K3S_VERSION" '
            'INSTALL_K3S_EXEC="server" "$install_script"',
        )

    def test_k3s_cleanup_preserves_status_and_reports_failures(self):
        matches = re.findall(
            r"(?ms)^cleanup_installer\(\) \{\n.*?^\}\ntrap cleanup_installer EXIT$",
            source(K3S),
        )
        self.assertEqual(len(matches), 1, "Expected exactly one K3s cleanup and EXIT trap")
        self.assertEqual(matches[0], APPROVED_CLEANUP, "Unapproved K3s cleanup")
        empty_path = Path("/nonexistent")
        self.assertFalse(empty_path.exists() or empty_path.is_symlink())
        bash = Path("/usr/bin/bash")
        self.assertTrue(bash.is_file() and os.access(bash, os.X_OK), "Missing /usr/bin/bash")
        fixture = """
set -Eeuo pipefail
root_tmp=/fixture
install_script="$root_tmp/install-k3s.sh"
sudo() {
  case "$*" in
    "rm -f -- /fixture/install-k3s.sh")
      printf 'rm\\n'
      [[ $failure != rm && $failure != both ]]
      ;;
    "rmdir -- /fixture")
      printf 'rmdir\\n'
      [[ $failure != rmdir && $failure != both ]]
      ;;
    *) printf 'Unexpected cleanup command\\n' >&2; return 99 ;;
  esac
}
operation() { return "$status"; }
"""
        installer = "/fixture/install-k3s.sh"
        directory = "/fixture"
        cases = {
            "none": (),
            "rm": (installer,),
            "rmdir": (directory,),
            "both": (installer, directory),
        }
        for status in (0, 23):
            for failure, targets in cases.items():
                with self.subTest(status=status, failure=failure):
                    result = subprocess.run(
                        [
                            str(bash),
                            "--noprofile",
                            "--norc",
                            "-c",
                            'status=$1; failure=$2\n' + fixture
                            + matches[0] + "\noperation\n",
                            "fixture",
                            str(status),
                            failure,
                        ],
                        text=True,
                        capture_output=True,
                        env={"PATH": str(empty_path), "LC_ALL": "C"},
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(result.stdout, "rm\nrmdir\n")
                    self.assertEqual(
                        result.stderr,
                        "".join(f"[WARN] Failed to remove K3s staging path: {target}\n"
                                for target in targets),
                    )

    def test_k3s_cleanup_rejects_changed_or_duplicate_excerpt_without_running_bash(self):
        changed = APPROVED_CLEANUP.replace("  local status=$?", "  local status=$? # inert")
        for text, error in (
            (changed, "Unapproved K3s cleanup"),
            (APPROVED_CLEANUP + "\n" + APPROVED_CLEANUP, "Expected exactly one"),
        ):
            with self.subTest(error=error):
                with patch(f"{__name__}.source", return_value=text), patch("subprocess.run") as run:
                    with self.assertRaisesRegex(AssertionError, error):
                        self.test_k3s_cleanup_preserves_status_and_reports_failures()
                    run.assert_not_called()

    def test_kubeconform_checks_unique_literal_name_and_digest_before_extraction(self):
        self.assert_in_order(
            source(KUBECONFORM),
            'awk -v archive="$archive" \'$2 == archive { print $1 }\'',
            "if (( ${#checksum_entries[@]} != 1 )); then",
            "exit 1",
            'if [[ "$upstream_checksum" != "$KUBECONFORM_LINUX_AMD64_SHA256" ]]; then',
            "exit 1",
            "sha256sum --check -",
            "tar -xzf",
        )

    def test_kubeconform_checks_path_and_links_before_install(self):
        self.assert_in_order(
            source(KUBECONFORM),
            'case "$binary_member" in',
            '""|/*|../*|*/../*|*/..|..)',
            "exit 1",
            "tar -xzf",
            'if [[ -L "$binary_path" || ! -f "$binary_path" ]]; then',
            "exit 1",
            'if [[ $(stat -c %h -- "$binary_path") != 1 ]]; then',
            "exit 1",
            'install --mode=0755 "$binary_path"',
        )

    def test_flux_and_kubevirt_verify_before_install(self):
        flux = source("scripts/bootstrap/install-flux-cli.sh")
        self.assert_in_order(flux, "curl -fsSL", "sha256sum --check", "tar -xzf", "sudo install")
        vendor = source("scripts/vendor/vendor-platform-manifests.sh")
        for name in ("kubevirt-operator.yaml", "kubevirt-cr.yaml"):
            with self.subTest(manifest=name):
                self.assert_in_order(
                    vendor,
                    f'releases/download/${{KUBEVIRT_VERSION}}/{name}',
                    f'  {name}\' |',
                    "sha256sum --check",
                    f'install -m 0644 "$tmp/{name}"',
                )


if __name__ == "__main__":
    unittest.main()
