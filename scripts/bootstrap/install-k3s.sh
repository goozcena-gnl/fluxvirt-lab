#!/usr/bin/env bash
set -Eeuo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# shellcheck disable=SC1091
source "$repo_root/versions.env"
verify_only=false

if [[ ${1:-} == '--verify-only' ]]; then
  verify_only=true
  shift
fi

if (($# > 0)); then
  echo "Usage: $0 [--verify-only]" >&2
  exit 2
fi

verify_k3s_installer() {
  : "${K3S_INSTALL_SCRIPT_PATH:?K3S_INSTALL_SCRIPT_PATH is missing from versions.env.}"
  : "${K3S_INSTALL_SCRIPT_COMMIT:?K3S_INSTALL_SCRIPT_COMMIT is missing from versions.env.}"
  : "${K3S_INSTALL_SCRIPT_SHA256:?K3S_INSTALL_SCRIPT_SHA256 is missing from versions.env.}"

  local installer_path="$repo_root/$K3S_INSTALL_SCRIPT_PATH"

  if [[ ! -f "$installer_path" ]]; then
    echo "[ERROR] Pinned K3s installer copy is missing: $installer_path" >&2
    exit 1
  fi

  if ! printf '%s  %s\n' \
    "$K3S_INSTALL_SCRIPT_SHA256" \
    "$installer_path" |
    sha256sum --check --status; then
    echo "[ERROR] Pinned K3s installer checksum mismatch: $installer_path" >&2
    exit 1
  fi
}

verify_k3s_installer

if [[ "$verify_only" == true ]]; then
  printf 'Verified pinned K3s installer %s (commit %s).\n' \
    "$K3S_VERSION" \
    "$K3S_INSTALL_SCRIPT_COMMIT"
  exit 0
fi

"$repo_root/scripts/preflight/check-ubuntu-kvm.sh"

if command -v k3s >/dev/null 2>&1; then
  echo 'K3s is already installed. Refusing to overwrite it automatically.' >&2
  k3s --version || true
  exit 2
fi

sudo install -d -m 0755 /etc/rancher/k3s
cat <<'EOF' | sudo tee /etc/rancher/k3s/config.yaml >/dev/null
write-kubeconfig-mode: "0640"
disable:
  - traefik
  - servicelb
node-label:
  - "fluxvirt.dev/role=lab"
protect-kernel-defaults: false
EOF

root_tmp=$(sudo mktemp -d /tmp/fluxvirt-k3s.XXXXXXXXXX)
install_script="$root_tmp/install-k3s.sh"
cleanup_installer() {
  local status=$?
  if ! sudo rm -f -- "$install_script"; then
    printf '[WARN] Failed to remove K3s staging path: %s\n' "$install_script" >&2 || :
  fi
  if ! sudo rmdir -- "$root_tmp"; then
    printf '[WARN] Failed to remove K3s staging path: %s\n' "$root_tmp" >&2 || :
  fi
  exit "$status"
}
trap cleanup_installer EXIT
sudo install -m 0700 -- "$repo_root/$K3S_INSTALL_SCRIPT_PATH" "$install_script"
if ! printf '%s  %s\n' \
  "$K3S_INSTALL_SCRIPT_SHA256" \
  "$install_script" |
  sudo sha256sum --check --status; then
  echo "[ERROR] Pinned K3s installer checksum mismatch in root-owned staging." >&2
  exit 1
fi
sudo env INSTALL_K3S_VERSION="$K3S_VERSION" INSTALL_K3S_EXEC="server" "$install_script"

mkdir -p "$HOME/.kube"
sudo cp /etc/rancher/k3s/k3s.yaml "$HOME/.kube/config"
sudo chown "$USER:$USER" "$HOME/.kube/config"
chmod 0600 "$HOME/.kube/config"
export KUBECONFIG="$HOME/.kube/config"

profile_line="export KUBECONFIG=\"\$HOME/.kube/config\""
grep -qxF "$profile_line" "$HOME/.profile" ||   printf '\n%s\n' "$profile_line" >> "$HOME/.profile"

wait_for_kubernetes_api_and_node() {
  local deadline=$((SECONDS + 300))

  while (( SECONDS < deadline )); do
    if kubectl get --raw='/readyz' >/dev/null 2>&1 &&
       [[ -n $(kubectl get nodes --no-headers 2>/dev/null) ]]; then
      return 0
    fi

    sleep 5
  done

  return 1
}

echo '[INFO] Waiting for Kubernetes API readiness and initial Node registration.'

if ! wait_for_kubernetes_api_and_node; then
  echo '[ERROR] Kubernetes API or initial Node did not become available within 300 seconds.' >&2
  sudo systemctl status k3s --no-pager --full || true
  exit 1
fi

kubectl wait --for=condition=Ready node --all --timeout=300s
kubectl get nodes -o wide

echo "K3s $K3S_VERSION installed. This confirms Kubernetes only; KubeVirt is not yet installed or validated."
