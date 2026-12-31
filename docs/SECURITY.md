# Security

## Implemented controls

### Repository and delivery

- GitHub Actions permissions restricted to `contents: read`;
- third-party actions pinned to immutable commit SHAs;
- Gitleaks scans the complete Git history;
- Trivy scans the repository for HIGH and CRITICAL findings;
- GitHub secret scanning and push protection are enabled;
- Dependabot version and security updates are enabled;
- `main` requires pull requests and both CI security checks;
- force pushes and branch deletion are blocked;
- review conversations must be resolved before merge.

### Credentials and secrets

The repository must not contain:

- passwords;
- PATs or API tokens;
- private SSH keys;
- kubeconfigs;
- SOPS or age private keys;
- cloud credentials;
- generated files containing secrets.

The KubeVirt guest SSH private key is stored outside the repository.

### Workloads

The container workload uses:

- a non-root user;
- dropped Linux capabilities;
- a read-only root filesystem;
- `RuntimeDefault` seccomp;
- disabled service-account token mounting;
- CPU and memory requests and limits;
- readiness and liveness probes.

The KubeVirt guest workload uses:

- SSH public-key authentication only on newly initialized guest disks;
- a non-sudo `devops` account on newly initialized guest disks;
- lab-only NodePort exposure for HTTP and SSH under the NAT-only boundary
  described in `docs/NETWORKING.md`.

Updating cloud-init does not revoke privileges already present on a persistent
guest disk. Existing guests must be assessed and migrated separately before
claiming the same non-sudo posture.

### Manual migration of existing guest privileges

This is an operator procedure, not an automatic bootstrap or Flux migration.

1. Make and verify a restorable backup of the guest disk using
   `docs/BACKUP-RESTORE.md`. Preserve a separate administrative recovery
   account or console and confirm it works before changing guest access.
2. From that recovery access, inspect `devops` group membership and effective
   sudo policy, including group grants and cloud-init-generated files under
   `/etc/sudoers.d`. Identify the exact grants before changing anything.
3. Remove `devops` from the sudo group if present. With `visudo`, remove its
   cloud-init passwordless sudo grant and any other identified sudo grants;
   do not delete unrelated entries. Validate the complete policy with
   `visudo -c` before ending the recovery session.
4. Keep the independent recovery session open. Coordinate a maintenance
   window, then end all pre-migration `devops` sessions and check for
   surviving processes with the previous group credentials. Account for
   detached sessions and services before restarting or stopping them.
   Do not assume that clearing the sudo cache refreshes group membership.
   Start a fresh login as `devops` and check the groups of that session
   with `id` (without a username). Clear cached sudo credentials and
   verify that sudo access is denied. From the recovery account, confirm
   the effective sudo policy for `devops`. A password prompt alone does
   not prove denial. If old privileges remain or cannot be ruled out,
   stop and investigate before declaring the migration complete.
5. If validation or access fails, use the independent recovery access to
   restore the previous policy or the verified backup. Record the result
   without including credentials.

### Supply chain

- component versions are pinned;
- upstream KubeVirt and CDI manifests are vendored;
- the K3s bootstrap executes a vendored upstream install script pinned to
  a specific K3s commit and verified by SHA-256 before any root
  execution;
- Repository CI checksum-verifies downloaded kubectl, Kubeconform,
  and Gitleaks release artifacts;
- mutable GitHub Action tags are prohibited for security-sensitive jobs.

## Threat boundaries

Treat the following as distinct trust boundaries:

- Windows host;
- VirtualBox hypervisor;
- outer Ubuntu VM;
- Kubernetes API;
- Flux deployment credentials;
- privileged KubeVirt components;
- CDI image sources;
- cloud-init data;
- KubeVirt guest;
- guest SSH credentials.

`/dev/kvm` intentionally exposes hardware virtualization and must not be
made broadly writable.

The VM HTTP and SSH NodePorts are intentionally retained for lab
demonstration. They are acceptable only behind the documented NAT-only,
loopback-forwarded VirtualBox boundary. UFW input rules alone do not prove
that forwarded NodePort traffic is restricted; additional interfaces or
exposure require separate controls and a new security review.

## Planned improvements

- SOPS with age for encrypted GitOps secrets;
- Kyverno policy enforcement;
- Kubernetes NetworkPolicies;
- SBOM generation;
- image signing and signature verification;
- dedicated vulnerability triage documentation;
- periodic credential and Git-history audits.

## Reporting security issues

Do not disclose active credentials or exploitable findings in a public
issue.

Revoke or rotate an exposed credential first, preserve relevant
evidence, and then document the remediation without reproducing the
secret.
