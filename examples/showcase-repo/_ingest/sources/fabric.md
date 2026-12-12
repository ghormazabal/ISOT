# Fabric de laboratorio (ficticio)

## core1

- ASN spine 65001, leaf 65002, border 65003.
- Peer upstream-doc: remoto 192.0.2.1 ASN 64512, local 192.0.2.2 (TEST-NET-1).
- MetalLB del clúster de plataforma en BGP. Pool 10.16.4.10-10.16.4.30, VIP de API 10.16.4.5.
- Hardening en mode remediate.

## edge2

Clonado de core1 y ya renombrado.

- ASN spine 65101, leaf 65102, border 65103.
- Peer upstream-doc: remoto 198.51.100.1 ASN 64513, local 198.51.100.2 (TEST-NET-2).
- MetalLB del clúster edge en L2. Pool 10.32.4.10-10.32.4.20, VIP de API 10.32.4.5.
- Hardening en mode audit.

VNI: 10→10010, 100→10100, 200→10200, 300→10300, 400→10400, 450→10450, 4094→14094.
