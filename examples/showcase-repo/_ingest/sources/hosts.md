# Notas de laboratorio (ficticias)

Sitios `core1` (principal) y `edge2` (clon ya limpio de core1).

## Servicios

- core1: syslog 10.16.1.10, ntp 10.16.1.11, dns 10.16.1.13
- edge2: syslog 10.32.1.10, ntp 10.32.1.11, dns 10.32.1.13

## Huecos

- core1-store-01: serial «?» (GAP-001).
- core1-worker-02: la hoja de MACs dice aa:bb:cc:00:00:32 y el inventario de cables dice aa:bb:cc:00:00:99 (GAP-002). No se elige.
- VLAN 450: una nota vieja no traía nombre; la revisión del 2026-12-01 la llama PEER (GAP-003, resuelto).
- edge2-vm-01: memoria «pendiente» (GAP-004).

## DCI

10.255.0.1/24 es anycast del address space `dci` en los dos DCGW.
core1-dcgw-01 además usa 10.255.0.2/24 y edge2-dcgw-01 usa 10.255.0.3/24.
El enlace se documenta en core1-dcgw-01 hacia edge2-dcgw-01 Ethernet48.
