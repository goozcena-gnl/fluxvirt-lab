# Networking

## MVP recommendation

Use the first VirtualBox adapter in **NAT** mode with explicit host port-forwarding rules. Ubuntu normally receives an address such as `10.0.2.15` through DHCP, but the project does not rely on that address from Windows.

Windows reaches the lab through loopback forwards:

| Purpose | Windows endpoint | Ubuntu/Node endpoint |
|---|---|---|
| Ubuntu SSH | `127.0.0.1:2222` | `22` |
| Kubernetes API, optional | `127.0.0.1:6443` | `6443` |
| Container demo | `127.0.0.1:30081` | `30081` |
| KubeVirt guest HTTP | `127.0.0.1:30080` | `30080` |
| KubeVirt guest SSH | `127.0.0.1:30022` | `30022` |

Traffic path:

```text
Windows 127.0.0.1:<forwarded-port>
  → VirtualBox NAT
  → Ubuntu Server NAT interface
  → K3s NodePort or SSH
  → container pod or KubeVirt VMI
```

KubeVirt uses pod-network masquerade for the first VM. The Service selects the VMI using `kubevirt.io/domain`.

## Why NAT first

- It works without depending on Wi-Fi bridge support.
- It avoids exposing the lab directly to the home LAN.
- It avoids home-router DHCP conflicts.
- It creates stable Windows endpoints even when the Ubuntu DHCP address changes.
- It is reproducible through `VBoxManage`.

## Optional host-only adapter

A second host-only adapter can provide direct host-to-Ubuntu addressing, but
leaves the NAT-only boundary described below. Do not add one without separate
NodePort controls and verification. Bridged networking has the same exposure
concern and is not the MVP default.

## Firewall

The Ubuntu baseline allows OpenSSH through UFW and adds input rules for the
Kubernetes API and NodePort traffic from the VirtualBox NAT subnet
`10.0.2.0/24`. These input rules do not establish a restriction on traffic
forwarded to pods by kube-proxy.

Treat the KubeVirt guest SSH and HTTP NodePorts as lab-only entry points.
The expected control boundary is:

- Windows loopback forwards managed by VirtualBox NAT;
- no additional host-only, bridged, or other adapter that makes the NodePorts
  reachable outside that NAT boundary;
- no direct exposure of ports `30022`, `30080`, or `30081` to the home LAN
  or WAN.

An additional interface can make NodePorts reachable even when the UFW input
rules appear restricted. Check all existing adapters, forwards and applicable
forwarding controls before using the lab; NAT configuration alone is not proof
that an existing VM has no other interfaces. Any restriction beyond the
NAT-only boundary requires separate enforcement and runtime verification.

MetalLB is intentionally excluded from the MVP because NAT forwarding plus NodePort already proves end-to-end connectivity with less address-management risk.
